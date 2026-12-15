"""쿠버네티스 매니페스트(k8s/*.yaml)와 Bash 스크립트의 "구조/문법" 검증 테스트.

[중요한 한계] 이 테스트는 실제 클러스터에 배포하지 않는다(이 PC 에 kubectl/kind/Docker 가 없다).
따라서 "YAML 이 문법적으로 맞고, 자원끼리 가리키는 이름·라벨이 서로 일치하며, 보안 설정이 빠지지 않았는지"만 확인한다.
쿠버네티스가 실제로 받아들이는지(API 스키마 검증, 이미지 실행, 정책 적용)는 별도로 확인해야 한다.

PyYAML(pip install pyyaml)이 없으면 YAML 테스트는 건너뛴다(unittest 의 skip). bash 가 없으면 셸 문법 검사를 건너뛴다.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import unittest

from miniwatch.alerts import AlertEngine, rules_from_config

try:
    import yaml  # YAML 을 파이썬 dict/list 로 읽는 외부 패키지(테스트 전용)
except ImportError:  # 없으면 None 으로 두고 아래에서 skipIf 로 건너뛴다
    yaml = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # 프로젝트 루트 폴더
K8S = os.path.join(ROOT, "k8s")


def load_all() -> dict:
    """k8s 폴더의 (kustomization·예시 Secret 제외) 모든 매니페스트를 {kind: 문서} 로 읽는다."""
    docs = {}
    for path in sorted(glob.glob(os.path.join(K8S, "*.yaml"))):
        if os.path.basename(path) in ("kustomization.yaml", "secret.example.yaml"):
            continue
        with open(path, encoding="utf-8") as f:
            for d in yaml.safe_load_all(f):   # 한 파일에 여러 문서(---)가 있어도 모두 읽는다
                docs[d["kind"]] = d
    return docs


@unittest.skipIf(yaml is None, "PyYAML 이 없어 건너뜀(pip install pyyaml)")
class ManifestTest(unittest.TestCase):
    """k8s/*.yaml 의 구조를 검사하는 테스트 모음(실제 클러스터 배포 검증은 아님)."""
    def test_자원끼리_이름과_라벨이_일치(self):
        """Deployment·Service·NetworkPolicy 가 같은 라벨의 Pod 를 가리키고, 포트 이름·볼륨·ConfigMap·네임스페이스가 서로 일치하는지 검증한다(이름이 어긋나면 쿠버네티스가 거부하거나 연결이 안 된다)."""
        d = load_all()
        self.assertEqual(set(d), {"Namespace", "ConfigMap", "Deployment", "Service", "NetworkPolicy"})
        dep, svc = d["Deployment"], d["Service"]
        labels = dep["spec"]["template"]["metadata"]["labels"]
        # Deployment 가 관리할 Pod 라벨(selector)이 Pod 템플릿 라벨과 달라지면 쿠버네티스가 거부한다.
        self.assertEqual(dep["spec"]["selector"]["matchLabels"], labels)
        self.assertEqual(svc["spec"]["selector"], labels)                       # Service 가 같은 Pod 를 가리킴
        self.assertEqual(d["NetworkPolicy"]["spec"]["podSelector"]["matchLabels"], labels)
        c = dep["spec"]["template"]["spec"]["containers"][0]
        port_names = [p["name"] for p in c["ports"]]
        self.assertIn(svc["spec"]["ports"][0]["targetPort"], port_names)        # Service 가 가리키는 포트 이름이 실제로 존재
        # 볼륨 마운트가 선언된 볼륨을 가리키는지, ConfigMap 이름이 일치하는지
        vols = {v["name"]: v for v in dep["spec"]["template"]["spec"]["volumes"]}
        for m in c["volumeMounts"]:
            self.assertIn(m["name"], vols)
        self.assertEqual(vols["config"]["configMap"]["name"], d["ConfigMap"]["metadata"]["name"])
        # 모든 자원이 같은 네임스페이스에 있어야 한다
        ns = d["Namespace"]["metadata"]["name"]
        for kind in ("ConfigMap", "Deployment", "Service", "NetworkPolicy"):
            self.assertEqual(d[kind]["metadata"]["namespace"], ns)

    def test_보안_설정과_probe가_빠지지_않음(self):
        """비 root 실행, 읽기 전용 파일시스템, 권한 상승 금지, capabilities 제거, /healthz probe, 자원 제한, replicas 1, Dockerfile UID 일치가 유지되는지 검증한다."""
        dep = load_all()["Deployment"]
        pod = dep["spec"]["template"]["spec"]
        c = pod["containers"][0]
        self.assertTrue(pod["securityContext"]["runAsNonRoot"])
        self.assertTrue(c["securityContext"]["readOnlyRootFilesystem"])
        self.assertFalse(c["securityContext"]["allowPrivilegeEscalation"])
        self.assertEqual(c["securityContext"]["capabilities"]["drop"], ["ALL"])
        self.assertEqual(c["readinessProbe"]["httpGet"]["path"], "/healthz")    # 앱이 실제로 제공하는 경로
        self.assertEqual(c["livenessProbe"]["httpGet"]["path"], "/healthz")
        self.assertIn("limits", c["resources"])
        self.assertEqual(dep["spec"]["replicas"], 1)                            # SQLite 단일 쓰기 구조
        # args 는 Dockerfile CMD 를 통째로 대체하므로, 실행 파일은 command 로 따로 지정돼 있어야 한다.
        # (원격 CI 의 kind 클러스터에서 command 없이 args 만 있어 StartError 가 난 적이 있어 추가한 회귀 테스트)
        self.assertEqual(c["command"], ["python", "-m", "miniwatch"])
        self.assertTrue(all(a.startswith("--") for a in c["args"]))
        # Dockerfile 의 사용자 번호와 매니페스트의 runAsUser 가 같아야 파일 권한 문제가 없다.
        with open(os.path.join(ROOT, "Dockerfile"), encoding="utf-8") as f:
            self.assertIn("-u %d" % pod["securityContext"]["runAsUser"], f.read())

    def test_설정맵의_config는_앱이_읽을_수_있고_비밀값은_없다(self):
        """ConfigMap 안의 config.json 이 올바른 JSON 이고 앱의 규칙 파서가 받아들이는지, 비밀값이 없는지, kustomization 이 가리키는 파일이 모두 있는지 검증한다."""
        cm = load_all()["ConfigMap"]
        cfg = json.loads(cm["data"]["config.json"])        # JSON 문법 검증
        AlertEngine(rules_from_config(cfg))                # 앱의 규칙 파서가 그대로 받아들이는지(허용 연산자 등)
        # with 블록이 끝나면 파일을 닫아 테스트 중 파일 핸들이 남지 않게 한다.
        with open(os.path.join(K8S, "10-configmap.yaml"), encoding="utf-8") as f:
            text = f.read()
        self.assertNotRegex(text, r"hooks\.slack\.com|password|token", "ConfigMap 에 비밀값이 있으면 안 된다")
        # kustomization 이 가리키는 파일이 모두 존재하고, 예시 Secret 은 포함되지 않는지
        with open(os.path.join(K8S, "kustomization.yaml"), encoding="utf-8") as f:
            res = yaml.safe_load(f)["resources"]
        for r in res:
            self.assertTrue(os.path.exists(os.path.join(K8S, r)), r)
        self.assertNotIn("secret.example.yaml", res)


# shutil.which 는 PATH 순서대로 bash 를 찾는다. 반면 subprocess 에 "bash" 라고만 적으면 윈도우는 System32 의 WSL 런처
# (배포판이 없으면 오류만 내는 프로그램)를 먼저 집을 수 있어서, 찾은 전체 경로를 그대로 사용한다.
BASH = shutil.which("bash")


@unittest.skipIf(BASH is None or "system32" in BASH.lower(), "사용할 수 있는 bash 가 없어 건너뜀(WSL 런처는 제외)")
class ShellSyntaxTest(unittest.TestCase):
    """Bash 스크립트의 문법·줄바꿈을 검사하는 테스트 모음."""
    def test_bash_스크립트_문법(self):
        """scripts/linux/*.sh 가 문법 오류가 없고 CRLF 줄바꿈이 섞이지 않았는지 검증한다(bash -n 은 실행하지 않고 문법만 검사)."""
        scripts = glob.glob(os.path.join(ROOT, "scripts", "linux", "*.sh"))
        self.assertTrue(scripts)
        for s in scripts:
            with open(s, "rb") as f:
                body = f.read()
            # 윈도우식 줄바꿈(CRLF)이 섞이면 리눅스에서 실행이 깨진다.
            self.assertNotIn(b"\r\n", body, f"{s} 에 CRLF 줄바꿈이 있음")
            # bash -n = 실행하지 않고 문법만 검사. 반환코드 0 이면 문법 오류 없음.
            # (스크립트를 표준입력으로 넘기면 -n 이 무시되고 실제로 실행되어 버리므로, 프로젝트 루트에서 상대경로로 넘긴다.
            #  윈도우 절대경로 대신 상대경로를 쓰면 Git Bash 와 WSL 어느 쪽 bash 여도 읽을 수 있다.)
            rel = os.path.relpath(s, ROOT).replace(os.sep, "/")
            r = subprocess.run([BASH, "-n", rel], cwd=ROOT, capture_output=True)
            self.assertEqual(r.returncode, 0, f"{rel}: {r.stderr.decode('utf-8', 'replace')}")


if __name__ == "__main__":
    unittest.main()
