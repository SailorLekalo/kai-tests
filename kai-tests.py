#!/usr/bin/env python3
import subprocess, time, json, sys
from pathlib import Path
from time import sleep

import cleanup

ROOT = Path.cwd()
MANIFESTS_DIR = ROOT / "manifests"

def run(cmd, check=True):
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"Command failed: {cmd}\n{p.stderr}")
    return p.returncode, p.stdout.strip(), p.stderr.strip()

def check_crd(name):
    rc, _, _ = run(f"kubectl get crd {name}", check=False)
    return rc == 0

def ensure_namespace(ns):
    run(f"kubectl create namespace {ns} --dry-run=client -o yaml | kubectl apply -f -")

def log_job_pods(namespace, job_name):
    selector = f"job-name={job_name}"
    rc, out, _ = run(f"kubectl -n {namespace} get pods -l {selector} -o json", check=False)
    try:
        pods = json.loads(out).get("items", [])
    except Exception:
        pods = []
    for p in pods:
        phase = p.get("status", {}).get("phase", "Unknown")
        name = p["metadata"]["name"]
        print(f"[{job_name}] Pod {name}: {phase}")

def wait_for_job_completion(namespace, job_name, timeout=180):
    print(f"Waiting for Job {job_name} to finish (namespace {namespace})...")
    start = time.time()
    selector = f"job-name={job_name}"
    while time.time() - start < timeout:
        rc, out, _ = run(f"kubectl -n {namespace} get pods -l {selector} -o json", check=False)
        try:
            pods = json.loads(out).get("items", [])
        except Exception:
            pods = []
        if not pods:
            time.sleep(2)
            continue
        all_done = True
        for p in pods:
            phase = p.get("status", {}).get("phase", "Unknown")
            name = p["metadata"]["name"]
            print(f"[{job_name}] Pod {name}: {phase}")
            if phase not in ["Succeeded", "Failed"]:
                all_done = False
        if all_done:
            print(f"[{job_name}] Completed")
            return True
        time.sleep(2)
    print(f"[{job_name}] Timeout waiting for completion")
    return False

def wait_for_preemption_low(ns, selector, timeout=120):
    print("Waiting for preemption of low-priority workload...")
    start = time.time()
    while time.time() - start < timeout:
        rc, out, _ = run(f"kubectl -n {ns} get pods -l {selector} -o json", check=False)
        try:
            pods = json.loads(out).get("items", [])
        except Exception:
            pods = []
        running = [p for p in pods if p.get("status", {}).get("phase") == "Running"]
        if not running:
            print("No running low-priority pods found -> treated as preempted or finished")
            return True
        time.sleep(1)
    print("Preemption wait timeout")
    return False

def main():
    # Проверка CRD
    needed = ["podgroups.scheduling.run.ai", "queues.scheduling.run.ai"]
    missing = [n for n in needed if not check_crd(n)]
    if missing:
        print("Missing CRDs (KAI expectations):", missing)
        sys.exit(1)

    # Namespaces
    ensure_namespace("high-ns")
    ensure_namespace("low-ns")

    # Очереди
    QUEUE_MANIFESTS = {
        "department": MANIFESTS_DIR / "queue-department.yaml",
        "team-high": MANIFESTS_DIR / "queue-team-high.yaml",
        "team-low": MANIFESTS_DIR / "queue-team-low.yaml",
    }

    for q_name in ("department", "team-high", "team-low"):
        run(f"kubectl apply -f {QUEUE_MANIFESTS[q_name]}")

    # PriorityClass
    PRIORITY_MANIFESTS = {
        "poc-high": MANIFESTS_DIR / "priority-high.yaml",
        "poc-low": MANIFESTS_DIR / "priority-low.yaml",
    }

    for pc_name in ("poc-high", "poc-low"):
        run(f"kubectl apply -f {PRIORITY_MANIFESTS[pc_name]}")

    time.sleep(2)

    #test_1()
    #test_2()
    #test_3()

    #test_4_and_5()
    #test_6()
    test_7()
    cleanup.main()
    print("\nAll tests finished.")
def test_1():
    # TEST 1: Gang / concurrency
    print("\n=== TEST 1: Gang / concurrency ===")
    run(f"kubectl -n high-ns apply -f {MANIFESTS_DIR / 'kai-gang-1.yaml'}")
    wait_for_job_completion("high-ns", "kai-gang-1", timeout=120)

def test_2():
    # TEST 2: Exceed quota (team-low has small CPU quota, gang job should stay Pending)
    print("\n=== TEST 2: Exceed quota with Gang Job ===")

    # Применяем gang job
    run(f"kubectl -n low-ns apply -f {MANIFESTS_DIR / 'kai-gang-2.yaml'}")

    # Небольшая пауза, чтобы KAI Scheduler успел обработать PodGroup
    sleep(3)

    # Ждём пока gang pod'ы запустятся или останутся Pending
    print("Waiting to see if gang pods are scheduled (should remain Pending due to quota)...")

    # Проверка статуса подов gang job
    rc, out, _ = run(f"kubectl -n low-ns get pods -l job-name=kai-gang-2 -o json", check=False)
    try:
        pods = json.loads(out).get("items", [])
    except Exception:
        pods = []

    for p in pods:
        name = p["metadata"]["name"]
        phase = p.get("status", {}).get("phase", "Unknown")
        print(f"[kai-gang-2] Pod {name}: {phase}")

    # Опционально можно дождаться завершения (если освободятся ресурсы)
    wait_for_job_completion("low-ns", "kai-gang-2", timeout=60)
def test_3():
    # TEST 3: Preemption
    print("\n=== TEST 3: Preemption (low then high) ===")
    run(f"kubectl -n high-ns apply -f {MANIFESTS_DIR / 'kai-low-long.yaml'}")
    sleep(6)
    run(f"kubectl -n high-ns apply -f {MANIFESTS_DIR / 'kai-high-urgent.yaml'}")

    wait_for_preemption_low("high-ns", "kai.scheduler/queue=team-low", timeout=120)
    wait_for_job_completion("high-ns", "kai-high-urgent", timeout=180)
def test_4_and_5():
    # TEST 4: Sequential 10 gang jobs
    print("\n=== TEST 4: Sequential 10 Gang Jobs ===")
    for i in range(10):
        fname = MANIFESTS_DIR / f"kai-seq-{i}.yaml"
        run(f"kubectl -n high-ns apply -f {fname}")
    for i in range(10):
        wait_for_job_completion("high-ns", f"kai-seq-{i}", timeout=60)

    # TEST 5: Sequential 10 single jobs
    print("\n=== TEST 5: Sequential 10 Single Jobs ===")
    for i in range(10):
        fname = MANIFESTS_DIR / f"single-job-{i}.yaml"
        run(f"kubectl -n high-ns apply -f {fname}")
    for i in range(10):
        wait_for_job_completion("high-ns", f"single-job-{i}", timeout=120)
def test_6():
    # TEST 6: Elastic GPU workload
    print("\n=== TEST 6: Elastic GPU workload ===")

    ensure_namespace("gpu-ns")

    # Очередь
    run(f"kubectl apply -f {MANIFESTS_DIR / 'gpu-elastic.yaml'}")

    # Elastic job
    print("Applying elastic GPU job")
    run(f"kubectl -n gpu-ns apply -f {MANIFESTS_DIR / 'elastic-gpu-job.yaml'}")

    sleep(10)

    print("Initial elastic job pods (should be >= minReplicas)")
    run("kubectl -n gpu-ns get pods -l runai-job-name=elastic-gpu-job -o wide", check=False)

    print("Waiting for possible scale-up")
    sleep(20)
    run("kubectl -n gpu-ns get pods -l runai-job-name=elastic-gpu-job -o wide", check=False)

    # Конкурент
    print("Applying GPU blocker job")
    run(f"kubectl -n gpu-ns apply -f {MANIFESTS_DIR / 'gpu-blocker.yaml'}")

    print("Waiting for elastic job to shrink")
    sleep(20)
    run("kubectl -n gpu-ns get pods -l runai-job-name=elastic-gpu-job -o wide", check=False)

    print("Removing GPU blocker")
    run(f"kubectl -n gpu-ns delete -f {MANIFESTS_DIR / 'gpu-blocker.yaml'}")

    print("Waiting for elastic job to scale back up")
    sleep(20)
    run("kubectl -n gpu-ns get pods -l runai-job-name=elastic-gpu-job -o wide", check=False)
def test_7():
    # TEST 7: Parallelism / Resource Allocation
    print("\n=== TEST 7: Parallelism / Resource Allocation ===")

    ensure_namespace("gpu-ns")

    # Создаем простой Job с parallelism=3
    fname = MANIFESTS_DIR / "gpu-job.yaml"
    run(f"kubectl -n gpu-ns apply -f {fname}")

    # Ждем пока все поды либо запустятся, либо останутся Pending
    timeout = 120
    start = time.time()
    selector = "job-name=gpu-job"
    while time.time() - start < timeout:
        rc, out, _ = run(f"kubectl -n gpu-ns get pods -l {selector} -o json", check=False)
        try:
            pods = json.loads(out).get("items", [])
        except Exception:
            pods = []

        if not pods:
            time.sleep(2)
            continue

        all_done_or_pending = True
        for p in pods:
            name = p["metadata"]["name"]
            phase = p.get("status", {}).get("phase", "Unknown")
            cpu = p.get("spec", {}).get("containers", [{}])[0].get("resources", {}).get("requests", {}).get("cpu")
            mem = p.get("spec", {}).get("containers", [{}])[0].get("resources", {}).get("requests", {}).get("memory")
            gpu = p.get("spec", {}).get("containers", [{}])[0].get("resources", {}).get("requests", {}).get("nvidia.com/gpu")
            print(f"[gpu-job] Pod {name}: {phase}, requests: CPU={cpu}, MEM={mem}, GPU={gpu}")
            if phase not in ["Succeeded", "Failed", "Pending", "Running"]:
                all_done_or_pending = False

        if all_done_or_pending:
            break
        time.sleep(2)

    wait_for_job_completion("gpu-ns", "gpu-job", timeout=300)


if __name__ == "__main__":
    main()
