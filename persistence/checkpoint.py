"""
Checkpoint system for resumable scraping.
"""

import json
import time
from pathlib import Path
import logging

logger = logging.getLogger(__name__)

class CheckpointManager:
    """
    Manage checkpoints for resumable scraping.
    """
    def __init__(self, checkpoint_dir=".checkpoints"):
        """
        Initialize a checkpoint manager.
        
        Args:
            checkpoint_dir: Directory to store checkpoints
        """
        self.checkpoint_dir = Path(checkpoint_dir)
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        
    def save_checkpoint(self, job_id, data):
        """
        Save a checkpoint for a scraping job.
        
        Args:
            job_id: Unique identifier for the job
            data: Data to save in the checkpoint
        """
        path = self.checkpoint_dir / f"{job_id}.json"
        
        # Add timestamp to the checkpoint
        checkpoint_data = {
            "timestamp": time.time(),
            "data": data
        }
        
        try:
            with open(path, "w") as f:
                json.dump(checkpoint_data, f, indent=2)
            logger.info(f"Saved checkpoint for job {job_id}")
        except Exception as e:
            logger.error(f"Error saving checkpoint for job {job_id}: {e}")
            
    def load_checkpoint(self, job_id):
        """
        Load a checkpoint for a scraping job.
        
        Args:
            job_id: Unique identifier for the job
            
        Returns:
            dict: The checkpoint data, or None if not found
        """
        path = self.checkpoint_dir / f"{job_id}.json"
        
        if not path.exists():
            logger.info(f"No checkpoint found for job {job_id}")
            return None
            
        try:
            with open(path, "r") as f:
                checkpoint = json.load(f)
            logger.info(f"Loaded checkpoint for job {job_id} from {checkpoint['timestamp']}")
            return checkpoint
        except Exception as e:
            logger.error(f"Error loading checkpoint for job {job_id}: {e}")
            return None
            
    def list_checkpoints(self):
        """
        List all available checkpoints.
        
        Returns:
            list: List of job IDs with checkpoints
        """
        return [p.stem for p in self.checkpoint_dir.glob("*.json")]
        
    def delete_checkpoint(self, job_id):
        """
        Delete a checkpoint.
        
        Args:
            job_id: Unique identifier for the job
            
        Returns:
            bool: True if the checkpoint was deleted, False otherwise
        """
        path = self.checkpoint_dir / f"{job_id}.json"
        
        if path.exists():
            try:
                path.unlink()
                logger.info(f"Deleted checkpoint for job {job_id}")
                return True
            except Exception as e:
                logger.error(f"Error deleting checkpoint for job {job_id}: {e}")
                return False
        else:
            logger.warning(f"No checkpoint found for job {job_id}")
            return False
            
    def get_checkpoint_info(self, job_id):
        """
        Get information about a checkpoint.
        
        Args:
            job_id: Unique identifier for the job
            
        Returns:
            dict: Information about the checkpoint, or None if not found
        """
        checkpoint = self.load_checkpoint(job_id)
        
        if checkpoint is None:
            return None
            
        # Extract basic information
        return {
            "job_id": job_id,
            "timestamp": checkpoint["timestamp"],
            "timestamp_formatted": time.strftime(
                "%Y-%m-%d %H:%M:%S", 
                time.localtime(checkpoint["timestamp"])
            ),
            "data_keys": list(checkpoint["data"].keys())
        }
        
    def list_checkpoint_info(self):
        """
        List information about all checkpoints.
        
        Returns:
            list: List of checkpoint information dictionaries
        """
        return [
            self.get_checkpoint_info(job_id)
            for job_id in self.list_checkpoints()
        ]


def generate_job_id(prefix="job"):
    """
    Generate a unique job ID.
    
    Args:
        prefix: Prefix for the job ID
        
    Returns:
        str: A unique job ID
    """
    import uuid
    return f"{prefix}_{int(time.time())}_{uuid.uuid4().hex[:8]}"


def create_checkpoint_data(visited_pages, to_visit, seen_img_urls, 
                          saved_count, skipped_count, start_url, 
                          out_dir, max_pages, max_depth, offsite):
    """
    Create checkpoint data for a scraping job.
    
    Args:
        visited_pages: Set of visited pages
        to_visit: Queue of pages to visit
        seen_img_urls: Set of seen image URLs
        saved_count: Number of saved images
        skipped_count: Number of skipped images
        start_url: Starting URL
        out_dir: Output directory
        max_pages: Maximum number of pages to visit
        max_depth: Maximum crawl depth
        offsite: Whether to allow leaving the start domain
        
    Returns:
        dict: Checkpoint data
    """
    return {
        "visited_pages": list(visited_pages),
        "to_visit": list(to_visit),
        "seen_img_urls": list(seen_img_urls),
        "saved_count": saved_count,
        "skipped_count": skipped_count,
        "config": {
            "start_url": start_url,
            "out_dir": out_dir,
            "max_pages": max_pages,
            "max_depth": max_depth,
            "offsite": offsite
        }
    }