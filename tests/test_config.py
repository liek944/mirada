import json
import stat

from mirada import config
from mirada.config import DEFAULTS, parse_sections, reading_minutes, sanitize


def test_sanitize_defaults_for_garbage():
    for raw in (None, [], "x", 3):
        conf = sanitize(raw)
        assert {k: v for k, v in conf.items() if k != "remote_token"} == \
               {k: v for k, v in DEFAULTS.items() if k != "remote_token"}


def test_sanitize_drops_wrong_types_and_unknown_keys():
    conf = sanitize({"font_size": "grande", "voice": 1, "mode": "raro", "zzz": 1,
                     "float_geometry": [1, 2, 3]})
    assert conf["font_size"] == DEFAULTS["font_size"]
    assert conf["voice"] is DEFAULTS["voice"]
    assert conf["mode"] == "notch"
    assert conf["float_geometry"] == DEFAULTS["float_geometry"]
    assert "zzz" not in conf


def test_sanitize_clamps_ranges():
    conf = sanitize({"speed": 10_000, "font_size": 1, "remote_port": 80, "sensitivity": 55.7})
    assert conf["speed"] == 300
    assert conf["font_size"] == 10
    assert conf["remote_port"] == 1024
    assert conf["sensitivity"] == 55


def test_short_token_is_replaced():
    assert len(sanitize({"remote_token": "abc"})["remote_token"]) >= 16
    tok = "x" * 22
    assert sanitize({"remote_token": tok})["remote_token"] == tok


def test_defaults_not_shared_between_calls():
    a = sanitize({})
    a["float_geometry"][0] = 999
    assert sanitize({})["float_geometry"][0] == DEFAULTS["float_geometry"][0]


def test_load_and_save_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert config.load_conf()["mode"] == "notch"          # sin archivo
    conf = config.load_conf()
    conf["speed"] = 77
    config.save_conf(conf)
    assert json.loads((tmp_path / "mirada" / "config.json").read_text())["speed"] == 77
    assert config.load_conf()["speed"] == 77


def test_load_corrupt_file(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "mirada").mkdir()
    (tmp_path / "mirada" / "config.json").write_text("{no es json")
    assert config.load_conf()["speed"] == DEFAULTS["speed"]


def test_parse_sections():
    text = "# Uno\nhola\n\n## Dos\n#\nfin"
    assert parse_sections(text) == [("Uno", 0), ("Dos", 3), ("Sección 3", 4)]
    assert parse_sections("") == []


def test_reading_minutes():
    assert reading_minutes("palabra " * 140) == 1.0


def test_new_layout_options_validated():
    conf = sanitize({"panel_mode": "raro", "camera_x_pct": 150, "notch_width_pct": 3, "screen": 5})
    assert conf["panel_mode"] == "below"
    assert conf["camera_x_pct"] == 100
    assert conf["notch_width_pct"] == 15
    assert conf["screen"] == ""


def test_old_pixel_width_is_ignored():
    conf = sanitize({"notch_width": 620})
    assert "notch_width" not in conf
    assert conf["notch_width_pct"] == DEFAULTS["notch_width_pct"]


def test_language_option_and_translations():
    from string import Formatter

    from mirada.i18n import TEXTS, tr

    assert sanitize({"language": "en"})["language"] == "en"
    assert sanitize({"language": "fr"})["language"] == "es"
    assert sanitize({"language": 123})["language"] == "es"
    assert parse_sections("#\n", lang="en") == [("Section 1", 0)]
    assert tr("unknown", "action.settings") == "Ajustes"

    fmt = Formatter()
    for key, (es, en) in TEXTS.items():
        assert es and en, key
        es_fields = {f for _, f, _, _ in fmt.parse(es) if f is not None}
        en_fields = {f for _, f, _, _ in fmt.parse(en) if f is not None}
        assert es_fields == en_fields, key


def test_sanitize_validates_hex_colors():
    valid = sanitize({"text_color": "#AbCdEf", "accent_color": "#001122"})
    assert valid["text_color"] == "#AbCdEf"
    assert valid["accent_color"] == "#001122"

    for bad in ("red", "#fff", "#12345g", "#123456\n", '#fff"><b>x</b>', 123, None):
        conf = sanitize({"text_color": bad, "accent_color": bad})
        assert conf["text_color"] == DEFAULTS["text_color"]
        assert conf["accent_color"] == DEFAULTS["accent_color"]


def test_save_conf_sets_0600_permissions(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    conf = config.load_conf()
    config.save_conf(conf)

    cfg = tmp_path / "mirada" / "config.json"
    assert stat.S_IMODE(cfg.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(cfg.stat().st_mode) == 0o600

    # Incluso si existían permisos laxos en config.json o .tmp, save_conf los restringe a 0600.
    cfg.chmod(0o644)
    tmp = cfg.with_suffix(".json.tmp")
    tmp.write_text("{}", encoding="utf-8")
    tmp.chmod(0o644)
    config.save_conf(conf)
    assert stat.S_IMODE(cfg.stat().st_mode) == 0o600
    assert not tmp.exists()


def test_voice_mode_and_speech_lang_validated():
    from mirada.config import SPEECH_LANGS, VOICE_MODES

    assert VOICE_MODES == ("volume", "words")
    assert SPEECH_LANGS == ("auto", "en", "es")
    assert sanitize({})["voice_mode"] == "volume"
    assert sanitize({})["speech_lang"] == "auto"
    assert sanitize({"voice_mode": "words", "speech_lang": "en"})["voice_mode"] == "words"
    assert sanitize({"voice_mode": "words", "speech_lang": "es"})["speech_lang"] == "es"
    for bad in ("magic", 123, None, True):
        c = sanitize({"voice_mode": bad, "speech_lang": bad})
        assert c["voice_mode"] == "volume"
        assert c["speech_lang"] == "auto"
