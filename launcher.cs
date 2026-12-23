// dsh-lite 的 Windows 启动壳。
// 为什么要有它：Runner 的 -- 后面只能写一个“可执行文件”，
// 直接写 .py 或 .cmd 在有些 Windows 启动方式下不行，所以编译一个很小的 exe。
// 它只做两件事：找到 python.exe；把命令行参数原样交给 dsh_lite.py。
// 不截图、不读键盘、不清理环境变量（代理和临时 CA 都是继承下来的）。

using System;
using System.Diagnostics;
using System.IO;
using System.Text;

class DshLauncher
{
    // 按 Windows 命令行规则给一个参数加引号。
    // 参考 MSDN 的“Everyone quotes command line arguments the wrong way”。
    static string QuoteArg(string arg)
    {
        if (arg == null) arg = "";
        if (arg.Length == 0) return "\"\"";
        bool needQuote = false;
        for (int i = 0; i < arg.Length; i++)
        {
            char c = arg[i];
            if (c == ' ' || c == '\t' || c == '\n' || c == '\v' || c == '"')
            {
                needQuote = true;
                break;
            }
        }
        if (!needQuote) return arg;

        StringBuilder sb = new StringBuilder();
        sb.Append('"');
        int backslashes = 0;
        for (int i = 0; i < arg.Length; i++)
        {
            char c = arg[i];
            if (c == '\\')
            {
                backslashes++;
                continue;
            }
            if (c == '"')
            {
                sb.Append('\\', backslashes * 2 + 1);
                sb.Append('"');
                backslashes = 0;
                continue;
            }
            if (backslashes > 0)
            {
                sb.Append('\\', backslashes);
                backslashes = 0;
            }
            sb.Append(c);
        }
        if (backslashes > 0) sb.Append('\\', backslashes * 2);
        sb.Append('"');
        return sb.ToString();
    }

    static int TryRun(string exe, string leading, string script, string[] args)
    {
        StringBuilder line = new StringBuilder();
        line.Append(leading);
        line.Append(" -u ");
        line.Append(QuoteArg(script));
        for (int i = 0; i < args.Length; i++)
        {
            line.Append(' ');
            line.Append(QuoteArg(args[i]));
        }

        ProcessStartInfo psi = new ProcessStartInfo();
        psi.FileName = exe;
        psi.Arguments = line.ToString();
        psi.WorkingDirectory = Environment.CurrentDirectory;
        psi.UseShellExecute = false;
        // 不设置 psi.EnvironmentVariables：子进程默认继承整个环境
        // （HTTP_PROXY / HTTPS_PROXY / SSL_CERT_FILE / 临时 CA 都在里面）。
        psi.CreateNoWindow = false;

        Process p = Process.Start(psi);
        if (p == null) throw new Exception("could not start " + exe);
        p.WaitForExit();
        return p.ExitCode;
    }

    static int Main(string[] args)
    {
        try
        {
            // 脚本永远和 exe 放在同一个目录（不管从哪个目录启动）。
            string here = AppDomain.CurrentDomain.BaseDirectory;
            string script = Path.Combine(here, "dsh_lite.py");
            if (!File.Exists(script))
            {
                Console.Error.WriteLine("dsh.exe: dsh_lite.py not found next to dsh.exe (" + here + ")");
                return 2;
            }

            string forced = Environment.GetEnvironmentVariable("DSH_PYTHON");
            if (!string.IsNullOrEmpty(forced) && File.Exists(forced))
            {
                return TryRun(forced, "", script, args);
            }

            try
            {
                return TryRun("python.exe", "", script, args);
            }
            catch (System.ComponentModel.Win32Exception)
            {
                // 没有 python.exe 时再试 py 启动器（Windows 上常见）。
                return TryRun("py.exe", "-3", script, args);
            }
        }
        catch (Exception e)
        {
            Console.Error.WriteLine("dsh.exe: " + e.Message);
            Console.Error.WriteLine("Need Python 3.9+ on PATH, or set DSH_PYTHON to python.exe.");
            return 2;
        }
    }
}
