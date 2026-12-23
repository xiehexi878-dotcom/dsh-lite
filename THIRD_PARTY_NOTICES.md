# Third-party notices

This project is an independent, simplified course implementation. It reads and
refers to the design of DeepSeek Harness but does not include or copy its
source code.

## DeepSeek Harness

- Project: DeepSeek Harness (`deepseek-ai/deepseek-harness`)
- URL: https://github.com/deepseek-ai/deepseek-harness/tree/master
- License: MIT
- Copyright: Copyright (c) 2026 DeepSeek

Upstream files consulted (for design reference) are listed in
`docs/上游参考.md`. Upstream tree object looked at:
`9e7a0955611d0ce6ad198b8b750cbb90ee1d120b`.

DeepSeek Harness MIT license text:

```
MIT License

Copyright (c) 2026 DeepSeek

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

The small C# launcher uses only the .NET Framework base class library that
ships with Windows. Core Python uses only the standard library. Optional
third-party packages (`Pillow`, `pypdf`) are imported if present and are not
redistributed here.
