"""Shared test helpers."""
import boto3
from botocore.validate import validate_parameters

_CLIENTS = {}


def validate(service: str, operation: str, params: dict) -> None:
    """Check a request body against the service definition. Raises on a bad name or type."""
    if service not in _CLIENTS:
        _CLIENTS[service] = boto3.client(
            service,
            region_name="us-east-1",
            aws_access_key_id="AKIAFAKEFAKEFAKE0000",
            aws_secret_access_key="fake-secret-for-tests",
        )
    model = _CLIENTS[service].meta.service_model
    # boto3 method names are snake case; the model wants the operation name
    shape = model.operation_model(operation).input_shape
    validate_parameters(params, shape)
