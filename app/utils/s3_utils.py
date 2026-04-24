"""
S3 Utility Functions
Handles AWS S3 client initialization.
"""

import os
import boto3
from botocore.exceptions import NoCredentialsError

from app.core.logging import logger


def get_s3_client():
    """
    Create and return an S3 client using environment variables.
    
    Returns:
        boto3.client: Configured S3 client
        
    Raises:
        ValueError: If AWS credentials are not configured
    """
    aws_access_key = os.getenv("AWS_ACCESS_KEY_ID")
    aws_secret_key = os.getenv("AWS_SECRET_ACCESS_KEY")
    aws_region = os.getenv("AWS_REGION", "ap-south-1")
    
    if not aws_access_key or not aws_secret_key:
        raise ValueError(
            "AWS credentials not configured. Please set AWS_ACCESS_KEY_ID "
            "and AWS_SECRET_ACCESS_KEY in .env file"
        )
    
    try:
        s3_client = boto3.client(
            's3',
            aws_access_key_id=aws_access_key,
            aws_secret_access_key=aws_secret_key,
            region_name=aws_region
        )
        logger.info("✅ S3 client initialized successfully")
        return s3_client
    except Exception as e:
        logger.error(f"❌ Failed to initialize S3 client: {str(e)}")
        raise
