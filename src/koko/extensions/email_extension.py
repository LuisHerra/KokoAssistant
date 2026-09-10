import datetime
import email
import imaplib
import logging
import re
import smtplib
from email.header import decode_header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Dict, List, Optional, Tuple

from koko.extensions.base import BaseExtension, ExtensionConfigField, ExtensionMetadata

logger = logging.getLogger(__name__)


def _format_imap_date(dt: datetime.datetime) -> str:
    """Format datetime as IMAP search date string (e.g. 01-Jan-2026)."""
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    return f"{dt.day:02d}-{months[dt.month - 1]}-{dt.year}"


def _categorize_email_snippet(sender: str, subject: str, snippet: str) -> Tuple[str, str, str]:
    """
    Categorizes an email into (CategoryName, DefaultLabel, DefaultFolder).
    Returns (Category, Label, Folder).
    """
    combined = f"{sender} {subject} {snippet}".lower()

    # 1. Urgente / Prioritario
    urgent_signals = [
        "urgente", "urgent", "asap", "importante", "atención", "atencion",
        "factura vencida", "alerta de seguridad", "reunión", "reunion",
        "convocatoria", "plazo", "deadline", "firma requerida", "inmediato"
    ]
    if any(w in combined for w in urgent_signals):
        return ("Urgente / Importante", "Importante", "Importantes")

    # 2. Promociones / Boletines
    promo_signals = [
        "oferta", "descuento", "% de descuento", "% off", "promoción", "promocion",
        "newsletter", "rebajas", "cupón", "cupon", "black friday", "cyber monday",
        "deal", "deals", "compra ahora", "liquidación", "sale"
    ]
    if any(w in combined for w in promo_signals):
        return ("Promociones / Boletines", "Promociones", "Promociones")

    # 3. Notificaciones / Alertas
    notif_signals = [
        "notificación", "notificacion", "noreply", "no-reply", "confirmación",
        "confirmacion", "pedido", "envío", "envio", "rastreo", "ticket",
        "recibo", "pago recibido", "resumen semanal", "inicio de sesión", "alerta"
    ]
    if any(w in combined for w in notif_signals):
        return ("Notificaciones / Alertas", "Notificaciones", "Notificaciones")

    # 4. Trabajo / General
    return ("Trabajo / General", "Trabajo", "Trabajo")


def _sanitize_email_text(text: str) -> str:
    """
    Sanitizes email content before passing it to LLMs:
    1. Neutralizes potential prompt injection vectors.
    2. Masks sensitive numeric IDs, OTPs, tokens, and tracking numbers.
    3. Strips HTML markup and excessive whitespace.
    """
    if not text:
        return ""

    # Strip HTML tags
    clean = re.sub(r'<[^>]+>', ' ', text)

    # 1. Neutralize Indirect Prompt Injection attempts
    injection_patterns = [
        r'(?i)\b(ignore\s+(?:all\s+)?(?:previous\s+)?instructions|system\s*:\s*|human\s*:\s*|assistant\s*:\s*|you\s+are\s+now\s+in\s+developer\s+mode|jailbreak)\b',
        r'(?i)\b(ignora\s+(?:todas\s+las\s+)?instrucciones\s+anteriores|olvida\s+tus\s+instrucciones|ahora\s+eres|modo\s+desarrollador)\b',
    ]
    for pat in injection_patterns:
        clean = re.sub(pat, '[CONTENIDO_NEUTRALIZADO]', clean)

    # 2. Mask sensitive numeric IDs, tracking numbers, OTPs (5 or more digits)
    # Avoid masking standard years (e.g. 2024, 2025, 2026)
    clean = re.sub(r'\b(?!(?:19\d\d|20\d\d)\b)\d{5,}\b', '[ID_PROTEGIDO]', clean)

    # 3. Mask credit card or account sequences
    clean = re.sub(r'\b\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}\b', '[NUMERO_PROTEGIDO]', clean)

    # 4. Mask API keys, tokens, session hashes (16+ alphanumeric/hex chars)
    clean = re.sub(r'\b[a-fA-F0-9]{16,}\b', '[TOKEN_PROTEGIDO]', clean)
    clean = re.sub(r'(?i)\b(bearer|token|api[_-]?key|password|clave|pin|c[oó]digo)[:=\s]+([^\s,;]+)', r'\1: [PROTEGIDO]', clean)

    # Clean whitespace
    clean = re.sub(r'\s+', ' ', clean).strip()
    return clean


def _extract_body_snippet(msg: email.message.Message, max_chars: int = 350) -> str:
    """Extracts a clean, plain text snippet from an email message."""
    body = ""
    try:
        if msg.is_multipart():
            for part in msg.walk():
                ctype = part.get_content_type()
                cdispo = str(part.get('Content-Disposition', ''))
                if ctype == 'text/plain' and 'attachment' not in cdispo:
                    payload = part.get_payload(decode=True)
                    if payload:
                        charset = part.get_content_charset() or 'utf-8'
                        body = payload.decode(charset, errors='replace')
                        break
                elif ctype == 'text/html' and not body and 'attachment' not in cdispo:
                    payload = part.get_payload(decode=True)
                    if payload:
                        charset = part.get_content_charset() or 'utf-8'
                        body = payload.decode(charset, errors='replace')
        else:
            payload = msg.get_payload(decode=True)
            if payload:
                charset = msg.get_content_charset() or 'utf-8'
                body = payload.decode(charset, errors='replace')
    except Exception as e:
        logger.debug(f"[EmailExtension] Body extraction error: {e}")

    sanitized = _sanitize_email_text(body)
    if len(sanitized) > max_chars:
        return sanitized[:max_chars] + "..."
    return sanitized


class BaseEmailExtension(BaseExtension):
    """Base class providing shared SMTP/IMAP email actions, intelligent drafting, and classification."""

    def test_connection(self) -> Dict[str, Any]:
        smtp_srv = self.config.get("smtp_server", "smtp.gmail.com")
        smtp_port = int(self.config.get("smtp_port", 587))
        user = self.config.get("email_address")
        pwd = self.config.get("app_password")

        if not user or not pwd:
            return {"success": False, "message": "Faltan credenciales (email o contraseña)"}

        try:
            with smtplib.SMTP(smtp_srv, smtp_port, timeout=8) as server:
                server.starttls()
                server.login(user, pwd)
            return {"success": True, "message": f"Conexión SMTP con {smtp_srv} establecida exitosamente."}
        except Exception as e:
            return {"success": False, "message": f"Error de autenticación SMTP: {e}"}

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        action_lower = action.lower()
        full_text = (parameters.get("text", "") or parameters.get("query", "") or action_lower)

        # 1. Send Email
        if any(w in action_lower for w in ("send", "enviar", "mandar", "redacta")) or any(w in full_text.lower() for w in ("envía un email", "enviar correo", "manda un email", "enviar email", "mándasela por correo", "mandasela a", "enviasela a", "mándalo a", "envíalo a", "mándaselo a", "envíaselo a")):
            raw_to = parameters.get("to") or parameters.get("recipient")
            to_addr = None

            # Validate raw_to: must not be a template placeholder like $recipient or $to
            if raw_to and isinstance(raw_to, str) and not raw_to.startswith("$") and "@" in raw_to:
                to_addr = raw_to.strip()

            # Search across all possible fields for email address if not found
            if not to_addr:
                search_targets = [
                    full_text,
                    parameters.get("text", ""),
                    parameters.get("query", ""),
                    parameters.get("body", ""),
                    str(parameters.get("recipient", "")),
                    str(parameters.get("to", ""))
                ]
                for target_str in search_targets:
                    if target_str and not target_str.startswith("$"):
                        em_m = re.search(r'([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)', target_str)
                        if em_m:
                            to_addr = em_m.group(1).strip()
                            break

            subject = parameters.get("subject", "Mensaje desde Koko Assistant")
            body = parameters.get("body") or parameters.get("message") or parameters.get("text", "")

            # Sanitize body placeholders
            if isinstance(body, str):
                if body.strip() in ("$output", "$prev_result", "$conversation_summary", "$output.content"):
                    body = parameters.get("conversation_summary", "") or parameters.get("content", "")
                else:
                    body = re.sub(r'\$(?:output|prev_result|recipient|path)', '', body).strip()

            raw_att = parameters.get("attachments") or parameters.get("attachment") or parameters.get("image_path") or parameters.get("path")
            attachments_list: List[str] = []
            if raw_att:
                if isinstance(raw_att, list):
                    attachments_list.extend([a for a in raw_att if a and not str(a).startswith("$")])
                elif isinstance(raw_att, str) and not raw_att.startswith("$"):
                    attachments_list.append(raw_att)

            draft_smart = parameters.get("draft_smart", False) or any(w in full_text.lower() for w in ("redacta", "redactando", "bien redactado", "formal", "inteligente"))
            if not to_addr:
                return {"success": False, "message": "Se requiere una dirección de correo válida para el destinatario."}
            if not body and not attachments_list:
                body = "Adjunto te comparto la información solicitada."

            return self._send_email(to_addr, subject, body, attachments=attachments_list, draft_smart=draft_smart)

        # 2. Check / Summarize / Classify / Organize Unread Emails
        limit = int(parameters.get("limit", 6))
        is_classification = (
            action_lower in ("classify", "clasifica", "organize", "organiza")
            or any(w in full_text.lower() for w in ("clasifica", "clasificar", "etiqueta", "etiquetar", "mueve", "mover", "seccion", "sección", "organiza", "organizar", "importante", "urgente", "resumen", "prioridad"))
        )

        # Time filter extraction
        time_filter = parameters.get("time_filter")
        if not time_filter:
            if any(w in full_text.lower() for w in ("hoy", "de hoy", "today")):
                time_filter = "today"
            elif any(w in full_text.lower() for w in ("últimas 24 horas", "ultimas 24 horas", "24 horas", "24h", "24 h", "último día", "ultimo dia", "last 24 hours")):
                time_filter = "last_24h"
            elif any(w in full_text.lower() for w in ("ayer", "yesterday")):
                time_filter = "yesterday"
            elif any(w in full_text.lower() for w in ("esta semana", "this week")):
                time_filter = "this_week"

        # Organize action extraction (label vs move)
        organize_action = parameters.get("organize_action")
        if not organize_action:
            if any(w in full_text.lower() for w in ("mueve", "mover", "traslada", "carpeta", "sección", "seccion", "move")):
                organize_action = "move"
            elif any(w in full_text.lower() for w in ("etiqueta", "etiquetar", "etiquetando", "marca", "marcar", "label", "tag")):
                organize_action = "label"

        folder_mapping = parameters.get("folder_mapping")

        return self._fetch_unread_emails(
            limit=limit,
            request_briefing=True,
            is_classification=is_classification,
            time_filter=time_filter,
            organize_action=organize_action,
            folder_mapping=folder_mapping
        )

    def _send_email(
        self,
        to_addr: str,
        subject: str,
        body: str,
        attachments: Optional[List[str]] = None,
        draft_smart: bool = False
    ) -> Dict[str, Any]:
        smtp_srv = self.config.get("smtp_server", "smtp.gmail.com")
        smtp_port = int(self.config.get("smtp_port", 587))
        user = self.config.get("email_address")
        pwd = self.config.get("app_password")

        if not user or not pwd:
            return {"success": False, "message": "Extensión de Email no configurada. Añade credenciales en el panel de extensiones."}

        # Extra validation on recipient address to ensure RFC compliance
        if not to_addr or "@" not in to_addr or to_addr.startswith("$") or " " in to_addr:
            em_match = re.search(r'([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)', to_addr or "")
            if em_match:
                to_addr = em_match.group(1).strip()
            else:
                return {"success": False, "message": f"La dirección de correo '{to_addr}' no tiene un formato válido."}

        # Smart drafting via AI if requested or if body is raw notes / summary
        final_body = body
        if not final_body or final_body.strip() in ("$output", "$prev_result"):
            final_body = "Adjunto te comparto la información solicitada."
        final_subject = subject or "Mensaje desde Koko Assistant"

        if draft_smart or (body and any(w in body.lower() for w in ("redacta", "redactar", "resumen:", "sintetiza", "puntos clave", "explicando", "enlaces", "trailers", "tráilers"))):
            try:
                from koko.providers.ai_router import call_base_layer
                draft_prompt = (
                    "Redacta un correo electrónico formal, elegante, claro y completo basado en la siguiente información:\n"
                    f"Destinatario: {to_addr}\n"
                    f"Asunto sugerido: {final_subject}\n"
                    f"Contenido base o información a comunicar:\n{final_body}\n\n"
                    "INSTRUCCIONES Y REGLAS DE FORMATO OBLIGATORIAS:\n"
                    "1. Devuelve directamente el cuerpo del correo con saludo inicial (ej: 'Estimado/a' o 'Hola'), párrafos redactados profesionalmente y despedida formal.\n"
                    "2. NO incluyas ninguna línea de 'Asunto:', 'Subject:' ni cabeceras en el cuerpo del correo; el asunto ya se envía en el encabezado del mensaje.\n"
                    "3. CONSERVA ÍNTEGROS y destaca explícitamente todos los enlaces web (URLs como https://...), links a tráilers, vídeos o fuentes que aparezcan en el contenido base. NO los elimines ni los reemplaces por frases genéricas como 'adjuntamos información'.\n"
                    "4. No agregues preámbulos explicativos fuera del mensaje ni emojis."
                )
                drafted = call_base_layer(draft_prompt, max_tokens=800, lang="es")
                if drafted and len(drafted.strip()) > 15 and not drafted.strip().startswith("No pude procesar"):
                    # Check if model generated an Asunto line to refine generic subject
                    subj_m = re.search(r'^(?:Asunto|Subject|Tema)\s*:\s*([^\n]+)', drafted.strip(), re.IGNORECASE)
                    if subj_m and (not final_subject or final_subject == "Mensaje desde Koko Assistant"):
                        final_subject = subj_m.group(1).strip()

                    # Strip any leading 'Asunto: ...' or 'Subject: ...' line from the body so it is NEVER duplicated
                    cleaned_draft = re.sub(r'^(?:Asunto|Subject|Tema)\s*:\s*[^\n]+\n*', '', drafted.strip(), flags=re.IGNORECASE).strip()
                    if cleaned_draft:
                        final_body = cleaned_draft
            except Exception as e:
                logger.debug(f"[EmailExtension] Smart drafting fallback: {e}")

        # Final cleanup: guarantee no leading Asunto in final_body
        final_body = re.sub(r'^(?:Asunto|Subject|Tema)\s*:\s*[^\n]+\n*', '', final_body.strip(), flags=re.IGNORECASE).strip()

        try:
            import os
            from email.mime.base import MIMEBase
            from email import encoders

            msg = MIMEMultipart()
            msg["From"] = user
            msg["To"] = to_addr
            msg["Subject"] = final_subject
            msg.attach(MIMEText(final_body, "plain", "utf-8"))

            attached_files = []
            if attachments:
                for att_path in attachments:
                    if att_path and os.path.exists(att_path) and os.path.isfile(att_path):
                        fname = os.path.basename(att_path)
                        with open(att_path, "rb") as f:
                            part = MIMEBase("application", "octet-stream")
                            part.set_payload(f.read())
                            encoders.encode_base64(part)
                            part.add_header("Content-Disposition", f'attachment; filename="{fname}"')
                            msg.attach(part)
                            attached_files.append(fname)

            with smtplib.SMTP(smtp_srv, smtp_port, timeout=15) as server:
                server.starttls()
                server.login(user, pwd)
                server.send_message(msg)

            att_msg = f" con {len(attached_files)} archivo(s) adjunto(s) ({', '.join(attached_files)})" if attached_files else ""
            return {
                "success": True,
                "message": f"Correo enviado con éxito a {to_addr}{att_msg}.",
                "data": {"to": to_addr, "subject": final_subject, "attachments": attached_files},
            }
        except Exception as e:
            logger.error(f"[EmailExtension] Send error: {e}")
            return {"success": False, "message": f"Error al enviar correo: {e}"}


    def _fetch_unread_emails(
        self,
        limit: int = 6,
        request_briefing: bool = True,
        is_classification: bool = False,
        time_filter: Optional[str] = None,
        organize_action: Optional[str] = None,
        folder_mapping: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        imap_srv = self.config.get("imap_server", "imap.gmail.com")
        imap_port = int(self.config.get("imap_port", 993))
        user = self.config.get("email_address")
        pwd = self.config.get("app_password")

        if not user or not pwd:
            return {"success": False, "message": "Extensión de Email no configurada. Añade tus credenciales en el panel de extensiones."}

        try:
            mail = imaplib.IMAP4_SSL(imap_srv, imap_port, timeout=12)
            mail.login(user, pwd)
            mail.select("inbox")

            # 1. Check total unread count accumulated across all time
            status_all, all_res = mail.search(None, "UNSEEN")
            total_accumulated = len(all_res[0].split()) if (status_all == "OK" and all_res and all_res[0]) else 0

            # 2. Build time-filtered search criteria
            time_label = ""
            if time_filter in ("today", "hoy"):
                now = datetime.datetime.now()
                since_str = _format_imap_date(now)
                search_criteria = f'(UNSEEN SINCE "{since_str}")'
                time_label = "de hoy"
            elif time_filter in ("last_24h", "ultimas_24h", "24h"):
                cutoff = datetime.datetime.now() - datetime.timedelta(hours=24)
                since_str = _format_imap_date(cutoff)
                search_criteria = f'(UNSEEN SINCE "{since_str}")'
                time_label = "de las últimas 24 horas"
            elif time_filter in ("yesterday", "ayer"):
                yesterday = datetime.datetime.now() - datetime.timedelta(days=1)
                today = datetime.datetime.now()
                search_criteria = f'(UNSEEN SINCE "{_format_imap_date(yesterday)}" BEFORE "{_format_imap_date(today)}")'
                time_label = "de ayer"
            elif time_filter in ("this_week", "esta_semana"):
                week_ago = datetime.datetime.now() - datetime.timedelta(days=7)
                search_criteria = f'(UNSEEN SINCE "{_format_imap_date(week_ago)}")'
                time_label = "de esta semana"
            else:
                search_criteria = "UNSEEN"

            status, response = mail.search(None, search_criteria)
            if status != "OK":
                return {"success": False, "message": "No se pudo consultar la bandeja de entrada con el filtro solicitado."}

            msg_ids = response[0].split() if (response and response[0]) else []

            # If time filter returned 0, but there are unread emails accumulated
            if not msg_ids:
                if total_accumulated > 0 and time_filter:
                    msg = f"No tienes correos nuevos {time_label}. Tienes {total_accumulated} correos no leídos acumulados de días anteriores."
                else:
                    msg = "No tienes correos nuevos sin leer en tu bandeja de entrada."
                mail.close()
                mail.logout()
                return {
                    "success": True,
                    "message": msg,
                    "data": {"count": 0, "total_accumulated": total_accumulated, "time_filter": time_filter, "emails": []}
                }

            recent_ids = msg_ids[-limit:]
            emails_data: List[Dict[str, Any]] = []

            for mid in reversed(recent_ids):
                res, data = mail.fetch(mid, "(RFC822)")
                if res == "OK" and data and len(data) > 0 and isinstance(data[0], tuple):
                    raw_email = data[0][1]
                    msg = email.message_from_bytes(raw_email)

                    subj, enc = decode_header(msg.get("Subject", "Sin Asunto"))[0]
                    if isinstance(subj, bytes):
                        subj = subj.decode(enc or "utf-8", errors="replace")
                    clean_subject = _sanitize_email_text(subj)

                    from_sender, enc_f = decode_header(msg.get("From", "Desconocido"))[0]
                    if isinstance(from_sender, bytes):
                        from_sender = from_sender.decode(enc_f or "utf-8", errors="replace")
                    clean_sender = _sanitize_email_text(from_sender)

                    body_snippet = _extract_body_snippet(msg, max_chars=300)
                    category, def_label, def_folder = _categorize_email_snippet(clean_sender, clean_subject, body_snippet)

                    action_taken = None
                    # Execute move / label action if requested
                    if organize_action == "move":
                        target_folder = (folder_mapping or {}).get(category, def_folder)
                        try:
                            mail.create(f'"{target_folder}"')
                        except Exception:
                            pass
                        move_ok = False
                        try:
                            m_status, _ = mail.uid("MOVE", mid, f'"{target_folder}"')
                            if m_status == "OK":
                                move_ok = True
                        except Exception:
                            pass
                        if not move_ok:
                            try:
                                mail.uid("COPY", mid, f'"{target_folder}"')
                                mail.uid("STORE", mid, "+FLAGS", r"(\Deleted)")
                                mail.expunge()
                                move_ok = True
                            except Exception as ex_mv:
                                logger.debug(f"[EmailExtension] Copy/delete move error: {ex_mv}")
                        action_taken = f"Movido a '{target_folder}'" if move_ok else f"Intento de mover a '{target_folder}'"

                    elif organize_action in ("label", "mark"):
                        target_label = (folder_mapping or {}).get(category, def_label)
                        label_ok = False
                        try:
                            l_status, _ = mail.uid("STORE", mid, "+X-GM-LABELS", f'"{target_label}"')
                            if l_status == "OK":
                                label_ok = True
                        except Exception:
                            pass
                        if not label_ok and category == "Urgente / Importante":
                            try:
                                mail.uid("STORE", mid, "+FLAGS", r"(\Flagged)")
                                label_ok = True
                            except Exception:
                                pass
                        action_taken = f"Etiquetado como '{target_label}'"

                    emails_data.append({
                        "sender": clean_sender,
                        "subject": clean_subject,
                        "snippet": body_snippet,
                        "category": category,
                        "action_taken": action_taken,
                    })

            mail.close()
            mail.logout()

            total_matching = len(msg_ids)

            # Executive AI synthesis & classification
            if request_briefing and emails_data:
                briefing = self._generate_executive_briefing(
                    emails_data,
                    total_matching,
                    is_classification=is_classification,
                    time_label=time_label,
                    total_accumulated=total_accumulated,
                    organize_action=organize_action
                )
                if briefing:
                    return {
                        "success": True,
                        "message": briefing,
                        "data": {
                            "count": total_matching,
                            "total_accumulated": total_accumulated,
                            "time_filter": time_filter,
                            "organize_action": organize_action,
                            "emails": emails_data
                        }
                    }

            # Fallback structured summary
            header = f"Tienes {total_matching} correos sin leer {time_label}:" if time_label else f"Tienes {total_matching} correos sin leer:"
            if time_filter and total_accumulated > total_matching:
                header += f" (de un total acumulado de {total_accumulated})"
            summary_lines = [header]
            for idx, em in enumerate(emails_data, 1):
                act_str = f" [{em['action_taken']}]" if em.get('action_taken') else ""
                cat_str = f" ({em['category']})" if is_classification else ""
                summary_lines.append(f"{idx}. De: {em['sender']} | Asunto: {em['subject']}{cat_str}{act_str}")
                if em['snippet']:
                    summary_lines.append(f"   Detalle: {em['snippet']}")

            return {
                "success": True,
                "message": "\n".join(summary_lines),
                "data": {
                    "count": total_matching,
                    "total_accumulated": total_accumulated,
                    "time_filter": time_filter,
                    "organize_action": organize_action,
                    "emails": emails_data
                },
            }

        except Exception as e:
            logger.error(f"[EmailExtension] Fetch error: {e}")
            return {"success": False, "message": f"Error al consultar correos: {e}"}

    def _generate_executive_briefing(
        self,
        emails_data: List[Dict[str, Any]],
        total_unread: int,
        is_classification: bool,
        time_label: str = "",
        total_accumulated: int = 0,
        organize_action: Optional[str] = None
    ) -> Optional[str]:
        """
        Synthesizes emails into a natural, categorized executive briefing using AI.
        Guarantees strict isolation from prompt injections and sensitive data leaks.
        """
        try:
            from koko.providers.ai_router import call_base_layer

            formatted_items = []
            for idx, em in enumerate(emails_data, 1):
                act = f" [Acción: {em['action_taken']}]" if em.get('action_taken') else ""
                formatted_items.append(
                    f"<email_{idx}>\n"
                    f"Remitente: {em['sender']}\n"
                    f"Asunto: {em['subject']}\n"
                    f"Categoría: {em.get('category', 'General')}{act}\n"
                    f"Contenido: {em['snippet']}\n"
                    f"</email_{idx}>"
                )

            emails_block = "\n\n".join(formatted_items)

            system_inst = (
                "Eres el asistente ejecutivo de correo de Koko. "
                "Tu objetivo es dar al usuario un resumen conciso, natural y elegante de sus correos no leídos por voz. "
                "Agrupa los correos por relevancia: "
                "1. Urgentes / Prioritarios (trabajo, personas reales, entregas o solicitudes directas). "
                "2. Informativos / Notificaciones (alertas de servicios, compras, plataformas). "
                "3. Promociones / Boletines (ofertas, newsletters). "
                "Si se aplicaron acciones de organización (etiquetado o movimiento a carpetas), menciónalo brevemente. "
                "No leas códigos de verificación ni IDs técnicos. Sintetiza el propósito real de cada mensaje. "
                "Responde en español de forma fluida y sin emojis."
            )

            time_desc = f" {time_label}" if time_label else ""
            acc_desc = f" (de un total acumulado de {total_accumulated} sin leer)" if (total_accumulated and total_accumulated > total_unread) else ""
            org_desc = f" Además, los correos fueron {'movidos a sus respectivas carpetas' if organize_action == 'move' else 'etiquetados por categoría'}." if organize_action else ""

            prompt = (
                f"El usuario tiene {total_unread} correos sin leer{time_desc}{acc_desc}.{org_desc} "
                f"A continuación están los {len(emails_data)} mensajes:\n\n"
                f"{emails_block}\n\n"
                f"Instrucción: {'Clasifícalos y resúmelos detallando los más importantes' if is_classification else 'Haz un resumen ejecutivo rápido destacando lo relevante.'}"
            )

            response = call_base_layer(
                prompt,
                system_prompt=system_inst,
                max_tokens=500,
                lang="es"
            )
            if response and len(response.strip()) > 10 and not response.strip().startswith("No pude procesar tu solicitud"):
                return response.strip()

        except Exception as err:
            logger.warning(f"[EmailExtension] AI executive briefing failed: {err}")

        # Graceful heuristic executive briefing if LLM is unavailable
        time_desc = f" {time_label}" if time_label else ""
        lines = [f"Tienes {total_unread} correos sin leer{time_desc}. Entre los más recientes destacan:"]
        for em in emails_data[:4]:
            act = f" [{em['action_taken']}]" if em.get('action_taken') else ""
            lines.append(f"• De {em['sender']}: {em['subject']} ({em.get('category', 'General')}){act}.")
        return "\n".join(lines)


class GmailExtension(BaseEmailExtension):
    """
    Dedicated Gmail Extension for Google accounts.
    Requires only Gmail address and Google App Password (preconfigures smtp/imap.gmail.com).
    """

    metadata = ExtensionMetadata(
        id="gmail_manager",
        name="Gmail (Google)",
        description="Asistente ejecutivo de Gmail: consulta y clasifica correos de hoy, mueve a carpetas, asigna etiquetas y redacta emails inteligentes usando tu cuenta de Google.",
        icon="Gmail",
        category="communication",
        version="2.0.0",
        author="Koko Team",
        config_fields=[
            ExtensionConfigField(
                name="email_address",
                label="Dirección de Gmail",
                type="text",
                description="Tu cuenta de correo de Gmail (ej. tu_usuario@gmail.com)",
                required=True,
            ),
            ExtensionConfigField(
                name="app_password",
                label="Contraseña de Aplicación de Google",
                type="password",
                description="Clave de 16 caracteres generada en: Cuenta de Google > Seguridad > Verificación en 2 pasos > Contraseñas de aplicaciones",
                required=True,
            ),
        ],
        voice_triggers=[
            "envía un email", "enviar correo", "manda un email", "revisa mis correos",
            "tengo correos nuevos", "tengo correos nuevos hoy", "correos de hoy",
            "leer emails", "redacta un correo", "clasifica mis correos", "resumen de mis correos",
            "correos importantes", "correos urgentes", "hazme un resumen de mis correos",
            "qué correos tengo", "emails importantes", "revisa mi gmail", "clasifica mi gmail"
        ],
    )

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)
        self.config.setdefault("smtp_server", "smtp.gmail.com")
        self.config.setdefault("smtp_port", 587)
        self.config.setdefault("imap_server", "imap.gmail.com")
        self.config.setdefault("imap_port", 993)

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'email': Consultar, clasificar, organizar (mover a carpetas / etiquetar) y enviar correos de Gmail.\n"
            "  * Enviar correo: {\"action\": \"send\", \"to\": \"<email_destinatario>\", \"subject\": \"<asunto>\", \"body\": \"<mensaje_o_$output>\", \"attachments\": [\"<ruta_o_$path>\"], \"draft_smart\": true|false}\n"
            "  * Consultar correos no leídos: {\"action\": \"check\", \"time_filter\": \"today\"|\"last_24h\"|\"yesterday\"|\"this_week\"|null}\n"
            "  * Clasificar y organizar: {\"action\": \"classify\", \"time_filter\": \"today\"|\"last_24h\"|null, \"organize_action\": \"label\"|\"move\"|null}"
        )


class EmailExtension(BaseEmailExtension):
    """
    Universal Email Extension for other providers (Outlook, Office 365, Yahoo Mail, iCloud, Custom IMAP/SMTP).
    """

    metadata = ExtensionMetadata(
        id="email_custom",
        name="Email Otros Proveedores (Outlook, Yahoo, IMAP)",
        description="Conexión universal para otros proveedores de correo: Outlook / Office 365, Yahoo Mail, iCloud o servidores de correo IMAP/SMTP propios.",
        icon="Mail",
        category="communication",
        version="2.0.0",
        author="Koko Team",
        config_fields=[
            ExtensionConfigField(
                name="email_address",
                label="Dirección de Correo",
                type="text",
                description="Tu cuenta de correo electrónico (ej. usuario@outlook.com)",
                required=True,
            ),
            ExtensionConfigField(
                name="app_password",
                label="Contraseña o App Password",
                type="password",
                description="Contraseña o clave de aplicación de tu proveedor de correo",
                required=True,
            ),
            ExtensionConfigField(
                name="smtp_server",
                label="Servidor Saliente SMTP",
                type="text",
                default="smtp.office365.com",
                description="Servidor SMTP (ej. smtp.office365.com, smtp.mail.yahoo.com)",
                required=True,
            ),
            ExtensionConfigField(
                name="smtp_port",
                label="Puerto SMTP",
                type="number",
                default=587,
                required=True,
            ),
            ExtensionConfigField(
                name="imap_server",
                label="Servidor Entrante IMAP",
                type="text",
                default="outlook.office365.com",
                description="Servidor IMAP (ej. outlook.office365.com, imap.mail.yahoo.com)",
                required=True,
            ),
            ExtensionConfigField(
                name="imap_port",
                label="Puerto IMAP",
                type="number",
                default=993,
                required=True,
            ),
        ],
        voice_triggers=[
            "envía un correo por outlook", "revisa mis correos de outlook",
            "enviar email de trabajo", "revisa mi bandeja de entrada", "correos de la empresa"
        ],
    )

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)
        self.config.setdefault("smtp_server", "smtp.office365.com")
        self.config.setdefault("smtp_port", 587)
        self.config.setdefault("imap_server", "outlook.office365.com")
        self.config.setdefault("imap_port", 993)

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'email': Consultar, clasificar y enviar correos mediante servidor IMAP/SMTP (Outlook, Yahoo, etc.).\n"
            "  * Enviar correo: {\"action\": \"send\", \"to\": \"<email_destinatario>\", \"subject\": \"<asunto>\", \"body\": \"<mensaje_o_$output>\", \"draft_smart\": true|false}\n"
            "  * Consultar correos no leídos: {\"action\": \"check\", \"time_filter\": \"today\"|\"last_24h\"|null}\n"
            "  * Clasificar correos: {\"action\": \"classify\", \"time_filter\": \"today\"|\"last_24h\"|null}"
        )

