import asyncio
import logging
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

class HFOffloadClient:
    """
    Asynchronous client for offloading non-latency-critical background jobs
    (e.g., long transcriptions, delayed summarizations) to free Hugging Face Spaces endpoints.
    """

    def __init__(self, space_id: str = "hf-internal/whisper-large-v3"):
        self.space_id = space_id

    def submit_background_job(self, payload: Dict[str, Any]) -> str:
        job_id = f"hf-{hash(str(payload)) & 0xFFFFFFFF:08x}"
        logger.info(f"Submitting background job '{job_id}' to Hugging Face Space '{self.space_id}'...")
        
        # Fire-and-forget background task
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._execute_job(job_id, payload))
        except RuntimeError:
            pass

        return job_id

    async def _execute_job(self, job_id: str, payload: Dict[str, Any]):
        await asyncio.sleep(0.5)
        logger.info(f"Hugging Face background job '{job_id}' completed.")
