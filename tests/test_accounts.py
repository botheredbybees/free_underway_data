"""Account lines from a .env file, ported from the satellite and Argo sidecar tests."""
import os

from free_underway_data.accounts import load_env_file


def test_load_env_file_reads_only_account_lines_and_never_overrides(tmp_path, monkeypatch):
    env = tmp_path / '.env'
    env.write_text("# c\nS3_SECRET_KEY=nope\nCOPERNICUSMARINE_SERVICE_USERNAME='user1'\n"
                   'COPERNICUSMARINE_SERVICE_PASSWORD="p#ss$word"\nEARTHDATA_USERNAME=ed\nEARTHDATA_PASSWORD=already\n')
    for k in ('COPERNICUSMARINE_SERVICE_USERNAME', 'COPERNICUSMARINE_SERVICE_PASSWORD', 'EARTHDATA_USERNAME', 'S3_SECRET_KEY'):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv('EARTHDATA_PASSWORD', 'from-environment')
    assert load_env_file(str(env)) == 3
    assert os.environ['COPERNICUSMARINE_SERVICE_PASSWORD'] == 'p#ss$word'
    assert os.environ['EARTHDATA_PASSWORD'] == 'from-environment'
    assert 'S3_SECRET_KEY' not in os.environ
    assert load_env_file(str(tmp_path / 'missing')) == 0
