import pytest

from pckit import documents
from pckit.fake import FakePartnerCentral


@pytest.fixture
def fake(now):
    return FakePartnerCentral(clock=now)


def make(tmp_path, name, size):
    path = tmp_path / name
    path.write_bytes(b"x" * size)
    return path


def test_bucket_name():
    assert documents.BUCKET == "aws-partner-central-marketplace-ephemeral-writeonly-files"


@pytest.mark.parametrize("name", ["a.doc", "a.docx", "a.pdf", "a.png", "a.jpeg", "a.jpg", "a.xlsx", "a.csv", "a.txt", "A.PDF"])
def test_allowed_extensions(tmp_path, name):
    documents.check_file(make(tmp_path, name, 10))


def test_refuses_other_extensions(tmp_path):
    with pytest.raises(ValueError) as e:
        documents.check_file(make(tmp_path, "a.exe", 10))
    assert "doc" in str(e.value)


def test_upload_refuses_large_file(settings, tmp_path, fake):
    big = make(tmp_path, "big.pdf", int(4.5 * 1024 * 1024) + 1)
    s3 = fake.client("s3")
    with pytest.raises(ValueError) as e:
        documents.upload(settings, big, client=s3, account="123456789012")
    assert "4.5" in str(e.value) and fake.s3_objects == []


def test_image_limit_is_smaller(tmp_path):
    documents.check_file(make(tmp_path, "ok.png", int(3.75 * 1024 * 1024)))
    with pytest.raises(ValueError) as e:
        documents.check_file(make(tmp_path, "big.png", int(3.75 * 1024 * 1024) + 1))
    assert "3.75" in str(e.value)


def test_upload_builds_the_key_and_uri(settings, tmp_path, fake):
    path = make(tmp_path, "my note (final).txt", 20)
    uri = documents.upload(settings, path, client=fake.client("s3"), account="123456789012")
    obj = fake.s3_objects[0]
    assert obj["Bucket"] == documents.BUCKET
    assert obj["Key"].startswith("123456789012/") and obj["Key"].endswith("-my_note_final_.txt")
    assert uri == f"s3://{documents.BUCKET}/{obj['Key']}?versionId={obj['VersionId']}"


def test_upload_needs_version_id(settings, tmp_path):
    class S3:
        def put_object(self, **kw):
            return {"ETag": "x"}

    with pytest.raises(RuntimeError) as e:
        documents.upload(settings, make(tmp_path, "a.txt", 5), client=S3(), account="123456789012")
    assert "version" in str(e.value).lower()


def test_document_block():
    assert documents.document_block("a.txt", "s3://b/k?versionId=v") == {"type": "document", "filename": "a.txt", "s3Uri": "s3://b/k?versionId=v"}


def test_three_documents_at_most():
    doc = {"type": "document", "filename": "a", "s3Uri": "s"}
    text = {"type": "text", "text": "hi"}
    assert documents.limit([text, doc, doc, doc]) == [text, doc, doc, doc]
    with pytest.raises(ValueError) as e:
        documents.limit([text, doc, doc, doc, doc])
    assert "3" in str(e.value)
