# VEGA Voice Lab — third-party model provenance

## Model

- Name: Vega (Doom Eternal) RVC v2
- Source: https://huggingface.co/InductiveGrub/Vega
- Archive: Vega.zip (~100 MB)
- Contents: Vega.pth, added_IVF694_Flat_nprobe_1_Vega_v2.index
- Community listing: https://voice-models.com/model/1maiydl230i
- Measured config after MLX convert: version=v2, sr=40000, f0=True

## Storage (not in git)

Home directory cache on homemac:

- models/ (Vega.zip + unpacked weights)
- rvc-mlx-realtime/ (isolated MLX toolchain + venv)
- samples/ (say + RVC WAV outputs)
- bench/ (timing logs + REPORT.json)

Root path: HOME/Library/Caches/vega-voice-lab/

Do not commit .pth, .index, HuBERT/RMVPE caches, or the isolated .venv.

## License / redistribution

Hugging Face card has no declared license. Treat as third-party community weights.
Do not redistribute the weights inside Project VEGA releases or the git repository.

## Runtime

Offline conversion via tizee/rvc-mlx-realtime (rvc-mlx convert), Apple Silicon MLX.
PyTorch is used only for one-time .pth conversion inside the isolated venv.
