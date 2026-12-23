import boto3
import pytest

from pckit import config

@pytest.fixture
def settings(tmp_path):
    return config.Settings(key_file=None, profile=None, data_dir=tmp_path / "data",
                           source_product="Test App")


@pytest.fixture
def boto_session():
    return boto3.Session(aws_access_key_id="AKIAFAKEFAKEFAKE0000", aws_secret_access_key="fake-secret-for-tests",
                         region_name="us-east-1")
