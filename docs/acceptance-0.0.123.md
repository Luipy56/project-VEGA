# VEGA 0.0.123 - Human acceptance checklist

Do not mark human acceptance as passed automatically.

## Automated

- [ ] tests.test_message_queue_123 A-D PASS
- [ ] scripts/verify_mq_five_tts_123.py PASS (5 Qwen3 playbacks)
- [ ] tests.test_tts_qwen3_smoke_121 PASS

## Aqua / Finder

- [ ] Version v0.0.123
- [ ] Queue five "Say ping" while first is speaking: five audible replies in order
- [ ] Remove stays visible for pending rows; removes only that row
- [ ] STOP/NEXT cancels current audio and advances
- [ ] English-only still tracked separately if Spanish slips

## Rollback

git checkout v0.0.122 && ./scripts/rebuild-macos-app.sh
