# run_code language examples

`run_code(code, language)` runs the source in the current workspace. Default timeout is 8 seconds (up to 20).
Unavailable runtimes are reported with an available-language list.

| language | entry point / output | notes |
|---|---|---|
| `python` | `print(42)` | same as `run_python`; can `import dsh_crypto` |
| `powershell` | `Write-Output (6*7)` | Windows PowerShell or pwsh; execution policy set automatically |
| `java` | `public class Main { public static void main(String[] a) { System.out.println(6*7); } }` | source-file mode; class name `Main` is safest |
| `javascript` | `WScript.Echo(6*7)` | uses Node if installed, otherwise Windows JScript via cscript (ES3; no `console.log`) |
| `csharp` | `class Program { static void Main() { System.Console.WriteLine(6*7); } }` | compiled by .NET Framework csc; use classic Main, not top-level statements |
| `ruby` / `perl` / `php` | `puts 6*7` / `print 6*7` / `<?php echo 6*7; ?>` | only if installed |
| `go` / `rust` | normal `package main` / `fn main()` | compile time counts towards timeout; only if installed |
| `batch` | `@echo off` then `echo 42` | `cmd.exe /c`; only if installed |

## Common mistakes

- Java: a file with multiple public classes fails. One `public class Main` is enough.
- C#: old csc does not allow top-level statements; wrap code in a class with `static void Main()`.
- JavaScript under cscript: use `WScript.Echo(...)`, not `console.log(...)`.
- Code that only defines a function produces no output. Print the result.
- If a runtime is missing do not guess the output; switch to Python or another listed runtime.
- stdout is truncated after 5000 characters; print summaries/counts, not large arrays.

## Multi-language cipher work

The decryption helper `dsh_crypto` is Python. For other languages, port only the candidate loop and use the helper's output as a starting point; or generate candidates in Python and print k-best for inspection. A different language does not make an unsound assumption valid: verify the plaintext and matrix invertibility the same way.
