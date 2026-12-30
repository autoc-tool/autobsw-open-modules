"""Verify an AutoBsw module from the exact bytes to be installed or archived."""
import base64
from collections.abc import Mapping
from hashlib import sha256
import json
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


class SignatureError(ValueError):
    """A structurally valid module has no valid signature."""


def check_path(name: str):
    if not isinstance(name, str):
        raise ValueError("Expected a module path")
    for part in name.split("/"):
        if (not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", part) or part.endswith(".")
                or re.fullmatch(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", part.split(".")[0].upper())):
            raise ValueError(f"Unsafe module path: {name}")


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key: {key}")
        obj[key] = value
    return obj


def read_manifest(data: bytes) -> dict:
    spec = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_object)
    if not isinstance(spec, dict) or not isinstance(spec.get("files"), dict):
        raise ValueError("Expected a module manifest with a files object")
    scripts = spec.get("scripts", [])
    if not isinstance(scripts, list):
        raise ValueError("Expected a scripts array")
    rules = spec.get("rules")
    if rules is not None:
        check_path(rules)
        if not rules.endswith(".json"):
            raise ValueError(f"Invalid rules path: {rules}")
    if spec.get("derive") is not None and rules is None and not scripts:
        raise ValueError("Derivation requires rules or scripts")

    seen = {"module.json", "module.sig"}
    for name in [*spec["files"], *([rules] if rules is not None else []), *scripts]:
        check_path(name)
        if name.lower() in seen:
            raise ValueError(f"Duplicate module path: {name}")
        seen.add(name.lower())
    for script in scripts:
        if not script.endswith(".rhai"):
            raise ValueError(f"Invalid validation script path: {script}")
    required = [spec.get("definition")]
    if spec.get("derive") is not None:
        required.append(spec["derive"])
    for key in ("templates", "runtime"):
        if not isinstance(spec.get(key, {}), dict):
            raise ValueError(f"Expected a {key} object")
        required.extend(spec.get(key, {}))
    for source in required:
        check_path(source)
        if source not in spec["files"]:
            raise ValueError(f"Missing digest for {source}")
    return spec


def _digest(data):
    return sha256(data).hexdigest()


def module_digest(files: Mapping[str, bytes]) -> str:
    """Match the engine's package digest, preserving BOMs, whitespace and script order."""
    def read(name):
        if name not in files:
            raise ValueError(f"Missing module file: {name}")
        return files[name]

    manifest = read("module.json")
    spec = read_manifest(manifest)
    for path, expected in spec["files"].items():
        if _digest(read(path)) != expected:
            raise ValueError(f"Incorrect digest for {path}")
    digest = _digest(manifest)
    rules, scripts = spec.get("rules"), spec.get("scripts", [])
    if rules is None and not scripts:
        return digest
    data = read(rules) if rules is not None else b"[]"
    if not isinstance(json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_object), list):
        raise ValueError("Expected an array of rules")
    rule_hash = _digest(data)
    for script in scripts:
        source = read(script)
        if len(source) > 256 * 1024 or not source.decode("utf-8").strip():
            raise ValueError(f"Empty or oversized validation script: {script}")
        rule_hash = _digest(f"{rule_hash}:{script}:{_digest(source)}".encode())
    return _digest(f"{digest}:{rule_hash}".encode())


def _decode(data, length):
    encoded = data.removesuffix(b"\n")
    raw = base64.b64decode(encoded, validate=True)
    if len(raw) != length or base64.b64encode(raw) != encoded:
        raise ValueError("Expected canonical Base64")
    return raw


def verify_module(files: Mapping[str, bytes], public_key: bytes) -> str:
    """Use the trusted Base64 public key from contracts/module-signing.pub."""
    digest = module_digest(files)
    try:
        key = Ed25519PublicKey.from_public_bytes(_decode(public_key, 32))
    except ValueError as error:
        raise ValueError("Invalid module signing public key") from error
    if "module.sig" not in files:
        raise SignatureError("Missing module.sig")
    try:
        signature = _decode(files["module.sig"], 64)
        key.verify(signature, f"autobsw-free-module-v1\n{digest}\n".encode())
    except (ValueError, InvalidSignature) as error:
        raise SignatureError("Invalid module signature") from error
    return digest
