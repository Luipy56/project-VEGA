# VEGA 0.0.123 - Message Queue contract

`Input -> FIFO Queue -> Single Dispatcher -> Existing VEGA Pipeline -> Complete Speech -> Next Input`

Python-only scheduling. No LLM queue control. SpeechQueue unchanged.

Turn remains busy until agent execution AND associated playback drain (or STOP/NEXT).
