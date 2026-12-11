"""Run from the project root in a Colab terminal or a notebook shell cell."""
import subprocess
import sys


def run(*module_args):
    subprocess.run([sys.executable, "-m", *module_args], check=True)


if __name__ == "__main__":
    run("ml.prepare")
    run("ml.train", "--model", "svm")
    run("ml.train", "--model", "bilstm", "--device", "cuda", "--epochs", "4")
    for sector in ("banking", "ecommerce", "telecom"):
        settings = ("--freeze-distilbert-layers", "5", "--distilbert-batch-size", "8") if sector == "telecom" else ()
        run("ml.train", "--model", "distilbert", "--device", "cuda", "--sector", sector, "--epochs", "1", *settings)
