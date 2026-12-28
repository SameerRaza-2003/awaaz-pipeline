"""Confirm PyTorch sees the GPU and can run a matmul and a tiny transformer forward pass."""

import time

import torch


def main() -> None:
    print(f"torch {torch.__version__}, CUDA build {torch.version.cuda}")
    if not torch.cuda.is_available():
        raise SystemExit("CUDA is not available")
    dev = torch.device("cuda")
    props = torch.cuda.get_device_properties(dev)
    print(f"GPU: {props.name}, {props.total_memory / 2**30:.1f} GB, sm_{props.major}{props.minor}")

    a = torch.randn(4096, 4096, device=dev, dtype=torch.bfloat16)
    for _ in range(5):  # warm up cuBLAS so the timing below is steady-state
        a @ a
    torch.cuda.synchronize()
    start = time.perf_counter()
    for _ in range(20):
        a @ a
    torch.cuda.synchronize()
    tflops = 20 * 2 * 4096**3 / (time.perf_counter() - start) / 1e12
    print(f"bf16 matmul: {tflops:.1f} TFLOPS")

    layer = torch.nn.TransformerEncoderLayer(768, 12, batch_first=True).to(dev)
    out = layer(torch.randn(8, 128, 768, device=dev))
    print(f"transformer forward OK, output {tuple(out.shape)}")


if __name__ == "__main__":
    main()
