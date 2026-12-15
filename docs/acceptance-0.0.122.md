# VEGA 0.0.122 - Human acceptance checklist

Do not mark human acceptance as passed automatically.

## Automated

- [ ] `python -m unittest tests.test_message_queue_122 -v` (16 scenarios) PASS
- [ ] `python -m unittest tests.test_tts_qwen3_smoke_121 -v` PASS (real Qwen3 path, not FakeSpeech/say)
- [ ] Regression sample (listening gate / speech safe) PASS

## Real integration (operator / Aqua)

- [ ] Launch `VEGA.app` from Finder (`~/Applications/VEGA.app`)
- [ ] Confirm version label shows **v0.0.122**
- [ ] While first answer is still speaking, type a second question and press RUN - it queues (no interrupt)
- [ ] Queue strip shows Running + pending
- [ ] After first speech ends, second turn starts automatically (FIFO)
- [ ] STOP/NEXT during speech cancels audio and advances (or Idle if empty)
- [ ] Remove a pending item without stopping the active turn
- [ ] Preview enqueue stays Preview after flipping to Execute before it runs
- [ ] No stuck microphone / ListeningGate after STOP/NEXT
- [ ] No unexpected Apple `say` fallback for approved Qwen3 voice

## Rollback

```bash
cd ~/Repos/project-VEGA
git checkout v0.0.121
./scripts/rebuild-macos-app.sh
```

Backup tag before rebuild: `v0.0.122` on this release; previous good: `v0.0.121`.
