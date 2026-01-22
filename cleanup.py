#!/usr/bin/env python3
import subprocess
from pathlib import Path

ROOT = Path.cwd()
MANIFESTS_DIR = ROOT / "manifests"

def run(cmd, check=True):
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if check and p.returncode != 0:
        print(f"[Error] Command failed: {cmd}\n{p.stderr}")
    return p.returncode, p.stdout.strip(), p.stderr.strip()

def cleanup_namespaces(namespaces):
    for ns in namespaces:
        print(f"Deleting namespace {ns} (including all jobs/pods)...")
        run(f"kubectl delete namespace {ns} --ignore-not-found")

def cleanup_priority_classes(priority_classes):
    for pc in priority_classes:
        print(f"Deleting PriorityClass {pc}...")
        run(f"kubectl delete priorityclass {pc} --ignore-not-found")

def cleanup_queues(queue_files):
    for qf in queue_files:
        print(f"Deleting Queue from manifest {qf}...")
        run(f"kubectl delete -f {qf} --ignore-not-found")

def cleanup_jobs(job_files):
    for jf in job_files:
        print(f"Deleting Job from manifest {jf}...")
        run(f"kubectl delete -f {jf} --ignore-not-found")


def main():
    namespaces = ["high-ns", "low-ns"]

    # PriorityClass
    priority_classes = ["poc-high", "poc-low"]
    cleanup_priority_classes(priority_classes)

    # Queues
    queue_files = [
        MANIFESTS_DIR / "queue-department.yaml",
        MANIFESTS_DIR / "queue-team-high.yaml",
        MANIFESTS_DIR / "queue-team-low.yaml"
    ]
    cleanup_queues(queue_files)

    # Jobs (все тестовые)
    job_files = [
        MANIFESTS_DIR / "kai-gang-1.yaml",
        MANIFESTS_DIR / "kai-low-1.yaml",
        MANIFESTS_DIR / "kai-low-2.yaml",
        MANIFESTS_DIR / "kai-low-long.yaml",
        MANIFESTS_DIR / "kai-high-urgent.yaml"
    ]

    # Добавляем sequential gang jobs
    job_files += [MANIFESTS_DIR / f"kai-seq-{i}.yaml" for i in range(10)]
    # Добавляем sequential single jobs
    job_files += [MANIFESTS_DIR / f"single-job-{i}.yaml" for i in range(10)]

    cleanup_jobs(job_files)

    # Удаляем сами namespaces (на всякий случай)
    cleanup_namespaces(namespaces)

    print("Cleanup completed.")

if __name__ == "__main__":
    main()
