import json
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class SupplyChainTests(unittest.TestCase):
    def test_cli_requires_actionable_config_for_wheel_install_without_repo_tree(self):
        from clearparcel.datawatch.cli import main
        stderr = io.StringIO()
        with patch.dict(os.environ, {}, clear=True), patch.object(Path, "is_file", return_value=False), \
             patch("sys.argv", ["watchtower", "status"]), patch("sys.stderr", stderr):
            self.assertEqual(main(), 3)  # tool failure, not a source error
        self.assertIn("Pass --config PATH or set CLEARPARCEL_WATCHTOWER_CONFIG", stderr.getvalue())

    def test_runtime_dependencies_are_exactly_constrained(self):
        lines = [
            line.strip() for line in (ROOT / "constraints.txt").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        self.assertGreaterEqual(len(lines), 20)
        self.assertTrue(all("==" in line for line in lines))
        self.assertFalse(any(">=" in line or "~=" in line for line in lines))

    def test_container_base_and_dependency_install_are_pinned(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("python:3.13-slim@sha256:", dockerfile)
        self.assertIn("COPY pyproject.toml README.md LICENSE constraints.txt", dockerfile)
        self.assertIn("--constraint constraints.txt", dockerfile)
        self.assertIn("pip uninstall -y pip setuptools", dockerfile)

    def test_container_refreshes_the_zlib_runtime_package(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("apt-get -o Acquire::Retries=0 update", dockerfile)
        self.assertRegex(dockerfile, r"install -y --no-install-recommends[^\n]*\bzlib1g\b")

    def test_container_requires_patched_zstd_runtime(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertRegex(dockerfile, r"install -y --no-install-recommends[^\n]*\blibzstd1\b")
        self.assertIn("dpkg --compare-versions", dockerfile)
        self.assertIn("ge 1.5.7+dfsg-1+deb13u1", dockerfile)

    def test_application_container_requires_patched_openssl_packages(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        install = next(line for line in dockerfile.splitlines()
                       if "install -y --no-install-recommends" in line)
        for package in ("openssl", "libssl3t64", "openssl-provider-legacy"):
            self.assertIn(package, install.split())
            guard = f"dpkg --compare-versions \"$(dpkg-query -W -f='${{Version}}' {package})\" ge 3.5.10-1~deb13u1"
            self.assertIn(guard, dockerfile)
        self.assertIn("USER 65532:65532", dockerfile)

    def test_application_container_requires_patched_glibc_and_shadow_packages(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        install = next(line for line in dockerfile.splitlines()
                       if "install -y --no-install-recommends" in line)
        floors = {
            "libc-bin": "2.41-12+deb13u6",
            "libc6": "2.41-12+deb13u6",
            "login.defs": "1:4.17.5-0+deb13u1",
            "passwd": "1:4.17.5-0+deb13u1",
        }
        for package, floor in floors.items():
            self.assertIn(package, install.split())
            guard = f"dpkg --compare-versions \"$(dpkg-query -W -f='${{Version}}' {package})\" ge {floor}"
            self.assertIn(guard, dockerfile)

    def test_county_scanner_requires_patched_xml_library_and_nonroot_runtime(self):
        dockerfile = (ROOT / "Dockerfile.county-scanner").read_text(encoding="utf-8")
        self.assertRegex(dockerfile, r"^FROM clamav/clamav:[^\n]+@sha256:[0-9a-f]{64}")
        self.assertIn("RUN apk add --no-cache --upgrade 'libxml2>=2.13.9-r5'", dockerfile)
        self.assertIn("'libssl3>=3.5.9-r1'", dockerfile)
        self.assertIn("'libcrypto3>=3.5.9-r1'", dockerfile)
        self.assertIn("'openssl>=3.5.9-r1'", dockerfile)
        for package in ("busybox", "busybox-binsh", "ssl_client"):
            self.assertIn(f"'{package}>=1.37.0-r32'", dockerfile)
        self.assertEqual([line for line in dockerfile.splitlines() if line.startswith("USER ")],
                         ["USER root", "USER clamav"])
        self.assertTrue(dockerfile.rstrip().endswith('ENTRYPOINT ["/init-unprivileged"]'))

    def test_build_inputs_exclude_private_configuration_and_attachments(self):
        # Audit WT31-10: a local docker build copies only the public example.
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        copies = [line for line in dockerfile.splitlines() if line.startswith("COPY ")]
        self.assertIn("COPY config/example_sources.json ./config/example_sources.json", copies)
        self.assertFalse([line for line in copies if line.split()[1].rstrip("/") == "config"], copies)
        dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
        for entry in ("config/*", "!config/example_sources.json", ".codex-attachments/", ".codex-remote-attachments/"):
            self.assertIn(entry, dockerignore)
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for entry in (".codex-attachments/", ".codex-remote-attachments/"):
            self.assertIn(entry, gitignore)

    def test_ci_emits_supply_chain_artifacts(self):
        workflow = (ROOT / ".github" / "workflows" / "watchtower-ci.yml").read_text(encoding="utf-8")
        self.assertIn("generate_supply_chain.py", workflow)
        self.assertIn("watchtower-sbom.cdx.json", workflow)
        self.assertIn("watchtower-provenance.json", workflow)
        # Assert the actions and that they are SHA-pinned, not which SHA, so
        # Dependabot updates do not break the suite.
        for action in ("actions/upload-artifact", "aquasecurity/trivy-action", "pypa/gh-action-pip-audit",
                       "github/codeql-action/init", "github/codeql-action/analyze"):
            self.assertRegex(workflow, rf"uses: {re.escape(action)}@[0-9a-f]{{40}}\b", action)

    def test_every_workflow_action_is_pinned_to_a_full_commit_sha(self):
        for path in (ROOT / ".github" / "workflows").glob("*.yml"):
            for line in path.read_text(encoding="utf-8").splitlines():
                match = re.search(r"\buses:\s*([^\s#]+)", line)
                if match and not match.group(1).startswith("./"):
                    self.assertRegex(match.group(1), r"@[0-9a-f]{40}$", f"{path.name}: {match.group(1)}")

    def test_base_image_has_a_single_source_of_truth(self):
        workflow = (ROOT / ".github" / "workflows" / "watchtower-ci.yml").read_text(encoding="utf-8")
        self.assertNotIn("sha256:", workflow)
        self.assertIn("sed -n 's/^FROM //p' Dockerfile", workflow)
        dependabot = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        self.assertIn('package-ecosystem: "docker"', dependabot)

    def test_production_builds_require_a_source_revision(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        guard = re.search(r'^RUN python -c "(.*build_info\.json.*)"$', dockerfile, re.M)
        self.assertIsNotNone(guard)
        cases = {("", "development"): 0, ("a" * 40, "production"): 0, ("b" * 64, "preview"): 0,
                 ("", "production"): 1, ("", "preview"): 1, ("not-a-sha", "development"): 1, ("a" * 40, "staging"): 1}
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "clearparcel" / "datawatch").mkdir(parents=True)
            for (revision, environment), expected in cases.items():
                env = {**os.environ, "WATCHTOWER_BUILD_REVISION": revision, "WATCHTOWER_BUILD_ENVIRONMENT": environment}
                result = subprocess.run([sys.executable, "-c", guard.group(1)], cwd=td, env=env, capture_output=True)
                self.assertEqual(result.returncode != 0, bool(expected), (revision, environment, result.stderr))

    def test_current_status_is_generated_from_authoritative_status(self):
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "sync_current_status.py"), "--check"],
            check=True,
        )

    def run_generator(self, root, *, base_image="python:3.13-slim@sha256:" + "b" * 64, os_lines="ca-certificates\t2025.1\ncurl\t8.1\n"):
        runtime = root / "runtime.json"
        os_inventory = root / "os.tsv"
        runtime.write_text(json.dumps({"python": "3.13.11", "components": []}), encoding="utf-8")
        os_inventory.write_text(os_lines, encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "generate_supply_chain.py"),
             "--constraints", str(ROOT / "constraints.txt"), "--revision", "a" * 40,
             "--base-image", base_image, "--image-digest", "sha256:" + "c" * 64,
             "--runtime-inventory", str(runtime), "--os-inventory", str(os_inventory),
             "--sbom", str(root / "sbom.json"), "--provenance", str(root / "provenance.json")],
            cwd=ROOT, capture_output=True, text=True,
        )

    def test_supply_chain_generator_rejects_unpinned_base_image_and_malformed_inventory(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.assertEqual(self.run_generator(root).returncode, 0)
            for base_image in ("", "python:3.13-slim", "python@sha256:" + "b" * 63):
                with self.subTest(base_image=base_image):
                    result = self.run_generator(root, base_image=base_image)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("digest-pinned", result.stderr)
            for line in ("curl 8.1\n", "\t8.1\n", "curl\t \n", ":amd64\t1.0\n"):
                with self.subTest(line=line):
                    result = self.run_generator(root, os_lines=line)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("Malformed OS inventory line", result.stderr)

    def test_supply_chain_generator_emits_cyclonedx_and_provenance(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sbom = root / "sbom.json"
            provenance = root / "provenance.json"
            runtime = root / "runtime.json"
            os_inventory = root / "os.tsv"
            runtime.write_text(json.dumps({"python": "3.13.11", "components": [
                {"name": "example-lib", "version": "1.2.3"},
            ]}), encoding="utf-8")
            os_inventory.write_text("ca-certificates\t2025.1\ncurl\t8.1\n", encoding="utf-8")
            revision = "a" * 40
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "generate_supply_chain.py"),
                    "--constraints", str(ROOT / "constraints.txt"),
                    "--revision", revision,
                    "--base-image", "python:3.13-slim@sha256:" + "b" * 64,
                    "--image-config-digest", "sha256:" + "c" * 64,
                    "--runtime-inventory", str(runtime),
                    "--os-inventory", str(os_inventory),
                    "--sbom", str(sbom),
                    "--provenance", str(provenance),
                ],
                check=True,
            )
            sbom_data = json.loads(sbom.read_text(encoding="utf-8"))
            prov_data = json.loads(provenance.read_text(encoding="utf-8"))
            self.assertEqual(sbom_data["bomFormat"], "CycloneDX")
            self.assertEqual(sbom_data["specVersion"], "1.6")
            self.assertEqual(len(sbom_data["components"]), 3)
            self.assertIn({"name": "clearparcel:image_config_digest", "value": "sha256:" + "c" * 64}, sbom_data["metadata"]["properties"])
            self.assertEqual(prov_data["image_config_digest"], "sha256:" + "c" * 64)
            self.assertIn({"name": "clearparcel:constraints_inventory_scope", "value": "dependency-input-only"}, sbom_data["metadata"]["properties"])
            self.assertEqual(prov_data["source_revision"], revision)
            self.assertEqual(prov_data["runtime_python_components"], 1)
            self.assertEqual(prov_data["runtime_os_components"], 2)
            self.assertEqual(prov_data["runtime_python"], "3.13.11")
            self.assertNotEqual(prov_data["runtime_python"], prov_data["build_host_python"])


if __name__ == "__main__":
    unittest.main()
