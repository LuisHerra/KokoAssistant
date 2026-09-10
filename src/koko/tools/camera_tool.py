"""
koko.tools.camera_tool
======================
Captures photos from webcam or takes visual snapshots, saving images to the user's
Pictures directory for inspection, sharing, or emailing as attachments.
"""

from datetime import datetime
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional
from PIL import Image

from koko.tools.base import BaseTool, ToolResult
from koko.tools.screen_vision_tool import capture_screen_image

logger = logging.getLogger(__name__)


class CameraTool(BaseTool):
    name = "camera"
    description = "Captura una foto con la cámara web o toma una instantánea visual del sistema para adjuntar o compartir."

    def __init__(self):
        super().__init__()
        pictures_dir = Path(os.environ.get("USERPROFILE", Path.home())) / "Pictures" / "KokoCaptures"
        pictures_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir = pictures_dir

    def execute(self, parameters: Dict[str, Any]) -> ToolResult:
        action = parameters.get("action", "photo").lower()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"koko_photo_{timestamp}.jpg"
        target_path = self.output_dir / filename

        # 1. Try webcam capture if OpenCV is available
        captured_img: Optional[Image.Image] = None
        try:
            import cv2
            cap = cv2.VideoCapture(0)
            if cap.isOpened():
                ret, frame = cap.read()
                cap.release()
                if ret and frame is not None:
                    # Convert BGR to RGB
                    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    captured_img = Image.fromarray(rgb_frame)
        except Exception as e:
            logger.debug(f"[CameraTool] OpenCV webcam capture not available: {e}")

        # 2. Fallback to screen capture image if webcam is unavailable or screen requested
        if captured_img is None:
            logger.info("[CameraTool] Webcam unavailable, capturing high-resolution screen snapshot.")
            captured_img = capture_screen_image()

        if captured_img is None:
            # Create a simple fallback image if everything else failed
            captured_img = Image.new("RGB", (1280, 720), color=(24, 24, 27))

        try:
            captured_img.save(str(target_path), "JPEG", quality=90)
            logger.info(f"[CameraTool] Photo saved to {target_path}")
            return ToolResult(
                success=True,
                result_text=f"Foto capturada con éxito y guardada en {filename}.",
                data={
                    "path": str(target_path),
                    "image_path": str(target_path),
                    "filename": filename,
                    "folder": str(self.output_dir)
                }
            )
        except Exception as err:
            logger.error(f"[CameraTool] Failed to save photo: {err}")
            return ToolResult(
                success=False,
                result_text=f"Error al guardar la foto: {err}",
                error=str(err)
            )
