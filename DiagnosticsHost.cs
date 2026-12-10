using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;

internal static class DiagnosticsHost
{
    private static string Quote(string value)
    {
        var result = new StringBuilder("\""); int slashes = 0;
        foreach (char ch in value)
        {
            if (ch == '\\') { slashes++; continue; }
            result.Append('\\', ch == '"' ? slashes*2+1 : slashes);
            result.Append(ch); slashes = 0;
        }
        result.Append('\\', slashes*2); return result.Append('"').ToString();
    }
    private static int Main(string[] args)
    {
        if (args.Length == 0) return 2;
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string app = Path.Combine(root, File.Exists(Path.Combine(root,"StarwardPlayer.exe")) ? "StarwardPlayer.exe" : "NEW_SWplayer.exe");
        var start = new ProcessStartInfo(app, String.Join(" ", args.Select(Quote))) { WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true };
        start.EnvironmentVariables["PYINSTALLER_RESET_ENVIRONMENT"] = "1";
        using (var process = Process.Start(start)) { process.WaitForExit(); return process.ExitCode; }
    }
}
