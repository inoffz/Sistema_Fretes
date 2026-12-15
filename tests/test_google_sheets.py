"""O envio ao Google precisa sempre ter um arquivo de certificados válido."""
import os

from fretes import config
from fretes.google_sheets import preparar_certificados


def test_preparar_certificados(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CAMINHO_BANCO", tmp_path / "banco.db")
    monkeypatch.delenv("REQUESTS_CA_BUNDLE", raising=False)
    caminho = preparar_certificados()
    assert caminho is not None and caminho.exists()
    assert "BEGIN CERTIFICATE" in caminho.read_text(encoding="utf-8")
    assert os.environ["REQUESTS_CA_BUNDLE"] == str(caminho)
