"""Offline CPU-only unit tests for safe Zero123 checkpoint loading."""

import sys
import types

import pytest

from pipeline import zero123_direct


def _install_fake_torch(monkeypatch, *, cuda_available=False, load_fn=None):
    fake_torch = types.ModuleType("torch")
    fake_torch.float16 = "float16"
    fake_torch.cuda = types.SimpleNamespace(is_available=lambda: cuda_available)
    fake_torch.device = lambda name: f"device({name})"

    calls = []

    def _default_load(path, **kwargs):
        calls.append((path, kwargs))
        return {"state_dict": {"weight": 1}}

    fake_torch.load = load_fn if load_fn is not None else _default_load
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    return fake_torch, calls


def test_get_device_reflects_cuda_availability(monkeypatch):
    _install_fake_torch(monkeypatch, cuda_available=False)
    assert zero123_direct._get_device() == "cpu"

    _install_fake_torch(monkeypatch, cuda_available=True)
    assert zero123_direct._get_device() == "cuda"


@pytest.mark.parametrize("filename", ["evil.pkl", "evil.pickle", "payload.txt", "no_extension"])
def test_load_checkpoint_safe_rejects_unsupported_extensions(tmp_path, filename):
    bad_file = tmp_path / filename
    bad_file.write_bytes(b"not a checkpoint")
    with pytest.raises(ValueError, match="Unsupported checkpoint format"):
        zero123_direct.load_checkpoint_safe(bad_file)


def test_load_checkpoint_safe_rejects_missing_and_directory_paths(tmp_path):
    with pytest.raises(FileNotFoundError, match="Checkpoint not found"):
        zero123_direct.load_checkpoint_safe(tmp_path / "missing.ckpt")

    subdir = tmp_path / "dir.ckpt"
    subdir.mkdir()
    with pytest.raises(FileNotFoundError, match="Checkpoint not found"):
        zero123_direct.load_checkpoint_safe(subdir)


def test_load_checkpoint_safe_uses_weights_only_true_for_torch_ckpt(tmp_path, monkeypatch):
    ckpt = tmp_path / "model.ckpt"
    ckpt.write_bytes(b"stub")
    _, calls = _install_fake_torch(monkeypatch)

    sd = zero123_direct.load_checkpoint_safe(ckpt)
    assert sd == {"weight": 1}
    assert calls == [(str(ckpt), {"map_location": "cpu", "weights_only": True})]


def test_load_checkpoint_safe_uses_safetensors_loader(tmp_path, monkeypatch):
    st_file = tmp_path / "model.safetensors"
    st_file.write_bytes(b"stub")

    calls = []
    fake_st = types.ModuleType("safetensors")
    fake_st_torch = types.ModuleType("safetensors.torch")

    def _load_file(path, device=None):
        calls.append((path, device))
        return {"layer.weight": 2}

    fake_st_torch.load_file = _load_file
    fake_st.torch = fake_st_torch
    monkeypatch.setitem(sys.modules, "safetensors", fake_st)
    monkeypatch.setitem(sys.modules, "safetensors.torch", fake_st_torch)

    sd = zero123_direct.load_checkpoint_safe(st_file)
    assert sd == {"layer.weight": 2}
    assert calls == [(str(st_file), "cpu")]


def test_load_checkpoint_safe_passes_safe_load_true_to_custom_loader(tmp_path, monkeypatch):
    ckpt = tmp_path / "default.ckpt"
    ckpt.write_bytes(b"stub")
    monkeypatch.setattr(zero123_direct, "CHECKPOINT", str(ckpt))

    calls = []

    def _fake_loader(path, *, safe_load=False):
        calls.append((path, safe_load))
        return {"raw": 3}

    sd = zero123_direct.load_checkpoint_safe(loader=_fake_loader)
    assert sd == {"raw": 3}
    assert calls == [(str(ckpt), True)]


def test_load_checkpoint_safe_rejects_non_mapping_payload(tmp_path):
    ckpt = tmp_path / "bad.pt"
    ckpt.write_bytes(b"stub")

    with pytest.raises(TypeError, match="state dict mapping"):
        zero123_direct.load_checkpoint_safe(ckpt, loader=lambda path, safe_load=False: ["not", "a", "dict"])


def test_load_zero123_pipeline_skips_unsafe_torch_load_and_requires_safetensors(monkeypatch):
    def _forbid_torch_load(*args, **kwargs):
        raise AssertionError("load_zero123_pipeline must not call torch.load")

    fake_torch, _ = _install_fake_torch(monkeypatch, cuda_available=False, load_fn=_forbid_torch_load)

    from_pretrained_calls = []
    moved_to = []

    class _FakePipe:
        def to(self, device):
            moved_to.append(device)
            return self

    class _FakeDiffusionPipeline:
        @staticmethod
        def from_pretrained(model_id, **kwargs):
            from_pretrained_calls.append((model_id, kwargs))
            return _FakePipe()

    fake_diffusers = types.ModuleType("diffusers")
    fake_diffusers.DiffusionPipeline = _FakeDiffusionPipeline
    monkeypatch.setitem(sys.modules, "diffusers", fake_diffusers)

    pipe = zero123_direct.load_zero123_pipeline()
    assert isinstance(pipe, _FakePipe)
    assert moved_to == ["cpu"]
    assert from_pretrained_calls == [
        (
            "stabilityai/stable-zero123",
            {
                "custom_pipeline": "zero123",
                "torch_dtype": fake_torch.float16,
                "use_safetensors": True,
            },
        )
    ]


def test_load_zero123_manual_enforces_safe_load_true(tmp_path, monkeypatch):
    ckpt = tmp_path / "stable_zero123.ckpt"
    ckpt.write_bytes(b"stub")
    _install_fake_torch(monkeypatch)
    monkeypatch.setattr(zero123_direct, "COMFY_RUNTIME", "")

    loader_calls = []

    class _FakeTensor:
        def __init__(self, shape):
            self.shape = shape

        def clone(self):
            return self

    def _fake_load_torch_file(path, *, safe_load=False):
        loader_calls.append((path, safe_load))
        return {
            "cc_projection.weight": _FakeTensor((4, 4)),
            "cc_projection.bias": _FakeTensor((4,)),
            "first_stage_model.encoder.weight": _FakeTensor((2, 2)),
        }

    class _FakeModelConfig:
        clip_vision_prefix = "cond_stage_model."

        def set_inference_dtype(self, dtype, manual_cast_dtype):
            self.dtype = (dtype, manual_cast_dtype)

    class _FakeModel:
        def __init__(self, cfg, device, cc_projection_weight, cc_projection_bias):
            self.loaded = None

        def load_model_weights(self, sd, prefix):
            self.loaded = (sd, prefix)

    comfy_pkg = types.ModuleType("comfy")
    comfy_utils = types.ModuleType("comfy.utils")
    comfy_utils.load_torch_file = _fake_load_torch_file
    comfy_det = types.ModuleType("comfy.model_detection")
    comfy_det.unet_prefix_from_state_dict = lambda sd: "model.diffusion_model."
    comfy_det.detect_unet_config = lambda sd, prefix: {"prefix": prefix}
    comfy_det.model_config_from_unet_config = lambda cfg, sd: _FakeModelConfig()
    comfy_mm = types.ModuleType("comfy.model_management")
    comfy_mm.get_torch_device = lambda: "cpu"
    comfy_mb = types.ModuleType("comfy.model_base")
    comfy_mb.Stable_Zero123 = _FakeModel
    comfy_mp = types.ModuleType("comfy.model_patcher")
    comfy_mp.ModelPatcher = lambda model, load_device, offload_device: ("patcher", model, load_device, offload_device)
    comfy_sd = types.ModuleType("comfy.sd")
    comfy_sd.VAE = lambda sd: ("vae", sd)
    comfy_cv = types.ModuleType("comfy.clip_vision")
    comfy_cv.load_clipvision_from_sd = lambda sd, prefix, flag: ("clipvision", prefix, flag)

    comfy_pkg.utils = comfy_utils
    comfy_pkg.model_detection = comfy_det
    comfy_pkg.model_management = comfy_mm
    comfy_pkg.model_base = comfy_mb
    comfy_pkg.model_patcher = comfy_mp
    comfy_pkg.sd = comfy_sd
    comfy_pkg.clip_vision = comfy_cv

    for name, mod in [
        ("comfy", comfy_pkg),
        ("comfy.utils", comfy_utils),
        ("comfy.model_detection", comfy_det),
        ("comfy.model_management", comfy_mm),
        ("comfy.model_base", comfy_mb),
        ("comfy.model_patcher", comfy_mp),
        ("comfy.sd", comfy_sd),
        ("comfy.clip_vision", comfy_cv),
    ]:
        monkeypatch.setitem(sys.modules, name, mod)

    patcher, clipvision, vae = zero123_direct.load_zero123_manual(ckpt)
    assert loader_calls == [(str(ckpt), True)]
    assert patcher[0] == "patcher"
    assert clipvision == ("clipvision", "cond_stage_model.", True)
    assert vae[0] == "vae"
    assert "encoder.weight" in vae[1]
