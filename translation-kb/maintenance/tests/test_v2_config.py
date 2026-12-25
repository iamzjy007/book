"""Offline acceptance tests for the example configuration and validation failures."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from kb.config import CONFIG, list_profiles, load_models, load_profile, load_routing


class ConfigTests(unittest.TestCase):
    def setUp(self):
        root = Path(r"D:\AntigravityTemp\translation-kb-v2")
        root.mkdir(parents=True, exist_ok=True)
        temp = TemporaryDirectory(dir=root, prefix="test_config_")
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)

    def test_profiles(self):
        self.assertEqual(list_profiles(), ["ancient_lit", "prophetic", "sermon", "theology"])
        for name in list_profiles():
            path = CONFIG / "profiles" / f"{name}.toml"
            self.assertEqual(load_profile(name), load_profile(path))
            self.assertEqual(load_profile(name)["profile_id"], name)
        ancient = load_profile("ancient_lit")
        self.assertEqual((ancient["ot_weight"], ancient["nt_weight"]), (1.0, 1.0))
        self.assertFalse(ancient["allow_typo_fix"])
        self.assertTrue(load_profile("prophetic")["allow_typo_fix"])
        for word in ("排比", "呼告", "直引"):
            self.assertIn(word, load_profile("sermon")["notes"])

    def test_examples(self):
        models = load_models(CONFIG / "models.example.toml")
        routing = load_routing(CONFIG / "routing.example.toml")
        self.assertEqual(set(routing["routes"]), set(list_profiles()))
        self.assertTrue(routing["budget"]["dry_run_default"])
        for provider in models["providers"].values():
            self.assertIn("api_key_env", provider)
            self.assertNotIn("api_key", provider)
            self.assertNotIn("base_url", provider)
        self.assertEqual(models["models"]["deepseek_v4_pro"]["input_microyuan_per_1m"], 9500000)

    def reject(self, loader, source, dest, pairs):
        original = (CONFIG / source).read_text(encoding="utf-8")
        for before, after in pairs:
            with self.subTest(field=before):
                self.assertIn(before, original)
                path = self.directory / dest
                path.write_text(original.replace(before, after, 1), encoding="utf-8")
                with self.assertRaises(ValueError):
                    loader(path)

    def test_invalid_profiles(self):
        self.reject(load_profile, "profiles/prophetic.toml", "sample.toml", [
            ("0.65", "2.81"), ("0.65", "nan"), ("0.9", "1.1"),
            ("= true", '= "true"'), ("= 3", "= false"), ("= 3", "= -1"),
            ('["*"]', '[1]'), ('["*"]', '["TYPO"]'), ("= []", '=[""]'), ("nt_weight", "typo")])

    def test_invalid_models_and_secrets(self):
        self.reject(load_models, "models.example.toml", "models.toml", [
            ("9500000", "-1"), ("9500000", "false"), ("300000", "0.1"),
            ("4096", "0"), ('"off"', '"always"'), ('"deepseek"', '"absent"'),
            ("openai_compatible", "invalid"), ("api_key_env", "api_key"),
            ("DEEPSEEK_API_KEY", "sk-example"), ("DEEPSEEK_API_KEY", "AIzaExample"),
            ("DEEPSEEK_API_KEY", r"\u0041IzaExample"), ("DEEPSEEK_BASE_URL", "https://example.invalid")])

    def test_routes_resolve_sibling_models(self):
        path = self.directory / "models.toml"
        path.write_bytes((CONFIG / "models.example.toml").read_bytes())
        self.reject(load_routing, "routing.example.toml", "routing.toml", [
            ("50000000", "-1"), ("50000000", "true"), ("= true", "= 1"),
            ("deepseek_v4_pro", "missing"), ("prophetic", "unknown_genre"),
            ('["deepseek_v4_pro", "qwen_max"]', "[]"), ("optional_logic_audit", "typo")])
        path.write_text(path.read_text(encoding="utf-8").replace("qwen_max", "renamed"), encoding="utf-8")
        route = self.directory / "routing.toml"
        route.write_bytes((CONFIG / "routing.example.toml").read_bytes())
        with self.assertRaises(ValueError):
            load_routing(route)
