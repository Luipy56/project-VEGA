# Third-party notices

## Visual reference — mac-stats (MIT)

Project VEGA’s liquid-glass UI draws **visual inspiration** from
[raro42/mac-stats](https://github.com/raro42/mac-stats) (frosted panels, edge
lighting, SF typography, compact utility layout). VEGA does **not** copy
mac-stats source code, Rust/Tauri architecture, or assets wholesale.

mac-stats is licensed under the MIT License:

```
MIT License

Copyright (c) 2024–2026 raro42

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Runtime dependency — pywebview

The VEGA window uses [pywebview](https://pywebview.flowrl.com/) (BSD-3-Clause)
with the native macOS WKWebView / Cocoa backend for vibrancy and Dictation-
compatible text input.


## Design reference — Swabble (MIT)

Always Listening wake/cooldown ideas were informed by
[openclaw/Swabble](https://github.com/openclaw/Swabble) (MIT). VEGA does **not**
vendor Swabble sources: Swabble requires macOS 26 SpeechAnalyzer APIs. VEGA's
listener is an independent Swift helper using `SFSpeechRecognizer` on-device.
