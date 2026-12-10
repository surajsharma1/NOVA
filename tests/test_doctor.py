import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import doctor  # noqa: E402

MEM_16 = "MemTotal:       16384000 kB\nMemFree: 1 kB\n"
MEM_4 = "MemTotal:        4096000 kB\n"


def test_ram_gb_reads_meminfo():
    assert 15 < doctor.ram_gb(MEM_16) < 16.5
    assert doctor.ram_gb("nothing here") == 0.0


def test_fresh_clone_without_model_gets_cloud_advice(tmp_path):
    m = doctor.inspect(tmp_path, cpus=8, meminfo=MEM_16, env={})
    assert m.local_model is False
    a = doctor.advise(m)
    assert a.mode == "cloud" and any("console.groq.com" in l for l in a.lines) and any("Ollama" in l for l in a.lines)


def test_small_laptop_with_model_still_gets_cloud_advice(tmp_path):
    d = tmp_path / "models" / "nova-functiongemma-v5-ct2"
    d.mkdir(parents=True)
    for f in ("model.bin", "tokenizer.json", "developer_prompt.txt"):
        (d / f).write_text("x")
    a = doctor.advise(doctor.inspect(tmp_path, cpus=2, meminfo=MEM_4, env={}))
    assert a.mode == "cloud" and "small side" in a.lines[0]


def test_capable_machine_with_model_gets_local(tmp_path):
    d = tmp_path / "models" / "nova-functiongemma-v5-ct2"
    d.mkdir(parents=True)
    for f in ("model.bin", "tokenizer.json", "developer_prompt.txt"):
        (d / f).write_text("x")
    assert doctor.advise(doctor.inspect(tmp_path, cpus=8, meminfo=MEM_16, env={})).mode == "local"


def test_env_override_points_at_another_model_folder(tmp_path):
    d = tmp_path / "elsewhere"
    d.mkdir()
    for f in ("model.bin", "tokenizer.json", "developer_prompt.txt"):
        (d / f).write_text("x")
    assert doctor.inspect(tmp_path, cpus=8, meminfo=MEM_16, env={"NOVA_GEMMA_DIR": str(d)}).local_model is True
