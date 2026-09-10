"""
Windows native Toast notifications for Koko Assistant.
Provides lightweight notifications without blocking or consuming memory.
Falls back through win10toast -> PowerShell WinRT -> simple console log.
"""

import logging
import subprocess
import sys
import threading

logger = logging.getLogger(__name__)


def show_toast(title: str, message: str, duration: int = 5, app_name: str = "Koko Assistant") -> bool:
    """
    Displays a Windows toast notification asynchronously in a background thread.
    Returns True if launched successfully.
    """
    def _run_toast():
        if sys.platform != "win32":
            logger.info(f"[NOTIF] {title}: {message}")
            return

        # 1. Try win10toast if installed
        try:
            from win10toast import ToastNotifier
            toaster = ToastNotifier()
            toaster.show_toast(
                title=title,
                msg=message,
                duration=duration,
                threaded=False
            )
            return
        except Exception:
            pass

        # 2. PowerShell Native Windows Runtime Toast fallback (Zero external dependencies)
        try:
            # Escape strings for powershell
            safe_title = title.replace('"', '`"').replace("'", "''")
            safe_message = message.replace('"', '`"').replace("'", "''")
            safe_app = app_name.replace('"', '`"').replace("'", "''")

            ps_script = f"""
            [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
            [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
            $template = @"
            <toast>
                <visual>
                    <binding template="ToastGeneric">
                        <text>{safe_title}</text>
                        <text>{safe_message}</text>
                    </binding>
                </visual>
            </toast>
"@
            $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
            $xml.LoadXml($template)
            $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
            $notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("{safe_app}")
            $notifier.Show($toast)
            """

            subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
                capture_output=True,
                timeout=8,
                creationflags=0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
            )
        except Exception as e:
            logger.debug(f"PowerShell toast notification fallback failed: {e}")

    t = threading.Thread(target=_run_toast, daemon=True)
    t.start()
    return True
