import os
import unittest
from unittest.mock import MagicMock, patch
from PIL import Image

from koko.extensions.email_extension import EmailExtension
from koko.nlu.intent_parser import IntentParser
from koko.nlu.schemas import IntentType, ParsedIntent
from koko.pipeline.orchestrator import KokoOrchestrator
from koko.tools.base import ToolResult


class TestReportedProblematicCases(unittest.TestCase):

    # -- CASE 1 & 2: Email sending with conversation summary & placeholder protection --
    def test_case1_recipient_placeholder_sanitization_and_extraction(self):
        ext = EmailExtension()
        ext.config = {
            'email_address': 'koko.assistant.bot@gmail.com',
            'app_password': 'abcd efgh ijkl mnop'
        }

        with patch('smtplib.SMTP') as mock_smtp:
            mock_server = MagicMock()
            mock_smtp.return_value.__enter__.return_value = mock_server

            res = ext.execute_action('send', {
                'to': '',
                'recipient': '',
                'text': 'Voy a enviar un correo a herrak.business@gmail.com con el resumen',
                'body': 'Resumen completo de la conversacion',
                'subject': 'Resumen de conversacion'
            })

            self.assertTrue(res.get('success') is True)
            sent_msg = mock_server.send_message.call_args[0][0]
            self.assertEqual(sent_msg['To'], 'herrak.business@gmail.com')

    def test_case2_email_with_previous_summary_standalone_turn(self):
        orch = KokoOrchestrator(play_audio=False, on_confirm_action=lambda info: True)  # Phase 0: user approves
        email_ext = orch.extension_manager.get_extension("email_custom")
        if email_ext:
            email_ext.config = {"email_address": "koko@example.com", "app_password": "pass"}
        orch.session_manager.clear_active_history()
        orch.session_manager.add_turn('Hola, quien eres?', 'Soy Koko, tu asistente inteligente.')
        orch.session_manager.add_turn('Resume las funciones web', 'Desarrolladores full-stack construyen productos escalables.')

        with patch.object(EmailExtension, '_send_email', return_value={'success': True, 'message': 'Correo enviado'}) as mock_send, \
             patch('koko.tools.email_tool.EmailTool.execute', return_value=ToolResult(success=True, result_text="Correo enviado a herrak.business@gmail.com")):
            res = orch.process_user_input('herrak.business@gmail.com, con el resumen que hiciste antes')

            self.assertTrue(res.success)

    def test_case2_file_write_conversation_summary_hola_txt(self):
        parser = IntentParser(ultra_mode=False, auto_ultra=False)
        query = 'quiero que anadas un resumen de nuestra conversacion en un archivo llamado hola.txt en el escritorio'
        intents = parser.parse_intent_list(query)

        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0].intent, IntentType.FILE_OPS)
        self.assertEqual(intents[0].parameters.get('action'), 'write')
        self.assertEqual(intents[0].parameters.get('target'), 'hola.txt')
        self.assertIn('escritorio', intents[0].parameters.get('folder_hint', '').lower())
        self.assertIn(intents[0].parameters.get('content'), ('$conversation_summary', '$output'))

    # -- CASE 3: Music for mood lifting without hallucinated overlap --
    def test_case3_mood_music_youtube_no_unwanted_splitting(self):
        parser = IntentParser(ultra_mode=False)
        query = 'Estoy un poco triston. Puedes ponerme musica en Youtube para animarme?'
        intents = parser.parse_intent_list(query)

        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0].intent, IntentType.YOUTUBE_CONTROL)
        self.assertEqual(intents[0].parameters.get('action'), 'play_video')
        q = intents[0].parameters.get('query', '').lower()
        self.assertIn('musica', q)
        self.assertIn('animar', q)

    # -- CASE 4: Screen Vision without contradictory LLM overlap --
    def test_case4_screen_vision_single_intent_and_no_refusal_overlap(self):
        parser = IntentParser(ultra_mode=False)
        query = 'Toma una captura de pantalla y dime que ves'
        intents = parser.parse_intent_list(query)

        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0].intent, IntentType.SCREEN_VISION)

        orch = KokoOrchestrator(play_audio=False)
        mock_img = Image.new('RGB', (800, 600), color=(100, 150, 200))

        with patch('koko.tools.screen_vision_tool.capture_screen_image', return_value=mock_img):
            with patch('koko.tools.screen_vision_tool.ScreenVisionTool._query_gemini_vision', return_value='Veo una pestana del navegador con la imagen de Thibaut Courtois en Wikimedia Commons.'):
                res = orch.process_user_input('Toma una captura de pantalla y dime que ves')
                self.assertTrue(res.success)
                self.assertIn('Thibaut Courtois', res.result_text)
                self.assertNotIn('No tengo la capacidad de acceder a tu pantalla', res.result_text)
                self.assertNotIn('Soy Jarvis', res.result_text)


    # -- CASE 5: KokoMusic and Repo Folder Resolution --
    def test_case5_open_kokomusic_folder(self):
        parser = IntentParser(ultra_mode=False)
        query = 'abre la carpeta KokoMusic'
        intents = parser.parse_intent_list(query)

        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(intents[0].parameters.get('action'), 'open')

        orch = KokoOrchestrator(play_audio=False)
        with patch('os.startfile') as mock_sf:
            res = orch.process_user_input('abre la carpeta KokoMusic')
            self.assertTrue(res.success)
            self.assertIn('KokoMusic', res.result_text)
            self.assertNotIn("'Music'", res.result_text)

    def test_case5_open_kokomusic_in_kokoworks_repo(self):
        parser = IntentParser(ultra_mode=False, auto_ultra=False)
        query = 'abre la carpeta KokoMusic que esta ubicado en el repositorio de KokoWorks'
        intents = parser.parse_intent_list(query)

        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(intents[0].parameters.get('action'), 'open')
        self.assertEqual(intents[0].parameters.get('target', '').lower(), 'kokomusic')
        self.assertEqual(intents[0].parameters.get('folder_hint', '').lower(), 'kokoworks')

        from koko.tools.system_tool import SystemActionTool
        tool = SystemActionTool()
        with patch('os.startfile') as mock_sf:
            res = tool.execute({'action': 'open', 'target': 'KokoMusic', 'folder_hint': 'KokoWorks'})
            self.assertTrue(res.success)
            self.assertIn('KokoMusic', res.result_text)
            self.assertTrue(res.data.get('path', '').endswith(os.path.join('KokoWorks', 'KokoMusic')))


    # -- CASE 6: CMD / Terminal Command Execution & Delegation --
    def test_case6_execute_command_in_cmd_explicit(self):
        parser = IntentParser(ultra_mode=False, auto_ultra=False)
        query = 'ejecuta npm run tauri build en la carpeta KokoAssistant'
        intents = parser.parse_intent_list(query)

        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(intents[0].parameters.get('action'), 'execute_command')
        self.assertEqual(intents[0].parameters.get('command'), 'npm run tauri build')
        self.assertEqual(intents[0].parameters.get('folder_hint', '').lower(), 'kokoassistant')

        from koko.tools.system_tool import SystemActionTool
        tool = SystemActionTool()
        with patch('subprocess.Popen') as mock_popen:
            res = tool.execute({'action': 'execute_command', 'command': 'npm run tauri build', 'folder_hint': 'KokoAssistant'})
            self.assertTrue(res.success)
            self.assertIn('npm run tauri build', res.result_text)
            self.assertEqual(res.data.get('command'), 'npm run tauri build')
            self.assertTrue(res.data.get('cwd', '').endswith('KokoAssistant'))
            mock_popen.assert_called_once()

    def test_case6_selection_and_followup_command_execution(self):
        parser = IntentParser(ultra_mode=False, auto_ultra=False)
        q1 = 'Puedes elegir el texto que tengo seleccionado y ejecutarlo en cmd.'
        intents1 = parser.parse_intent_list(q1)
        self.assertEqual(len(intents1), 1)
        self.assertEqual(intents1[0].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(intents1[0].parameters.get('action'), 'execute_command')

        q2 = '¿Puedes hacerlo tú en la carpeta KokoAssistant?'
        intents2 = parser.parse_intent_list(q2)
        self.assertEqual(len(intents2), 1)
        self.assertEqual(intents2[0].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(intents2[0].parameters.get('action'), 'execute_command')
        self.assertEqual(intents2[0].parameters.get('folder_hint', '').lower(), 'kokoassistant')

        orch = KokoOrchestrator(play_audio=False, on_confirm_action=lambda info: True)  # Phase 0: user approves
        orch.session_manager.clear_active_history()

        # Simulate Turn 1: Discuss command
        orch.session_manager.add_turn(
            "Puedes elegir el texto que tengo seleccionado y ejecutarlo en cmd. El sexto elemento es el comando npm run tauri build que aparece seleccionado en el bloc de notas.",
            "El comando `npm run tauri build` se puede ejecutar en la consola.",
            intent="system_action"
        )

        # Simulate Turn 2: Follow-up "¿Puedes hacerlo tú en la carpeta KokoAssistant?"
        with patch('subprocess.Popen') as mock_popen:
            res = orch.process_user_input('¿Puedes hacerlo tú en la carpeta KokoAssistant?')
            self.assertTrue(res.success)
            self.assertIn('npm run tauri build', res.result_text)
            self.assertIn('KokoAssistant', res.result_text)
            cmd_calls = [c for c in mock_popen.call_args_list if 'cmd.exe' in str(c)]
            self.assertEqual(len(cmd_calls), 1)

    # -- CASE 7: Direct YouTube Playback (Ride It by Regard) --
    def test_case7_youtube_play_video_ride_it_by_regard(self):
        parser = IntentParser(ultra_mode=False)
        query = 'reproduce en youtube ride it by regard'
        intents = parser.parse_intent_list(query)

        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0].intent, IntentType.YOUTUBE_CONTROL)
        self.assertEqual(intents[0].parameters.get('action'), 'play_video')
        self.assertIn('ride it', intents[0].parameters.get('query', '').lower())

        from koko.tools.youtube_tool import YouTubeTool
        tool = YouTubeTool()
        with patch('webbrowser.open'), patch('subprocess.Popen'):
            res = tool.execute(intents[0].parameters)
            self.assertTrue(res.success)
            self.assertIn('Reproduciendo', res.result_text)
            self.assertTrue('url' in res.data or 'video_id' in res.data)

    # -- CASE 8: Close Applications & Processes ("cierra spotify", "cerrar chrome") --
    def test_case8_close_spotify_and_apps(self):
        parser = IntentParser(ultra_mode=False)
        query = 'cierra spotify'
        intents = parser.parse_intent_list(query)

        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(intents[0].parameters.get('action'), 'close')
        self.assertEqual(intents[0].parameters.get('target', '').lower(), 'spotify')

        from koko.tools.system_tool import SystemActionTool
        tool = SystemActionTool()
        
        # Test tool execution with mock psutil / subprocess
        mock_proc = MagicMock()
        mock_proc.info = {'pid': 1234, 'name': 'Spotify.exe'}
        
        with patch('psutil.process_iter', return_value=[mock_proc]), patch('subprocess.run') as mock_sub:
            res = tool.execute({'action': 'close', 'target': 'spotify'})
            self.assertTrue(res.success)
            self.assertIn('Cerrando', res.result_text)
            self.assertIn('Spotify', res.result_text)
            mock_proc.terminate.assert_called_once()


if __name__ == '__main__':
    unittest.main()
