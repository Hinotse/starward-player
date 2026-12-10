using System;
using System.Diagnostics;
using System.Globalization;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using System.Web.Script.Serialization;

internal static class GameLauncher
{
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    private static extern bool SetDllDirectory(string path);
    internal static string Quote(string value)
    {
        var result = new StringBuilder("\"");
        int slashes = 0;
        foreach (char ch in value)
        {
            if (ch == '\\') { slashes++; continue; }
            if (ch == '"') result.Append('\\', slashes * 2 + 1);
            else result.Append('\\', slashes);
            result.Append(ch);
            slashes = 0;
        }
        result.Append('\\', slashes * 2);
        return result.Append('"').ToString();
    }

    private static string Scope(string executable)
    {
        using (var sha = SHA256.Create())
        {
            byte[] bytes = sha.ComputeHash(Encoding.UTF8.GetBytes(Path.GetFullPath(executable).ToLowerInvariant()));
            return BitConverter.ToString(bytes).Replace("-", "").ToLowerInvariant().Substring(0, 24);
        }
    }

    private static Process FindRunning(string executable)
    {
        foreach (Process process in Process.GetProcessesByName(Path.GetFileNameWithoutExtension(executable)))
        {
            try
            {
                if (!process.HasExited && String.Equals(Path.GetFullPath(process.MainModule.FileName), executable,
                    StringComparison.OrdinalIgnoreCase)) return process;
            }
            catch (System.ComponentModel.Win32Exception) { }
            catch (InvalidOperationException) { }
            process.Dispose();
        }
        return null;
    }

    private static void WriteSession(string playerFolder, Process game, string gameExe)
    {
        string profile = Path.Combine(playerFolder, "profile");
        Directory.CreateDirectory(profile);
        string target = Path.Combine(profile, "game-session.json");
        string temporary = target + "." + Guid.NewGuid().ToString("N") + ".tmp";
        string body = new JavaScriptSerializer().Serialize(new Dictionary<string,object> {
            {"pid", game.Id}, {"creation_time", game.StartTime.ToUniversalTime().ToFileTimeUtc()}, {"game_executable", gameExe}
        });
        File.WriteAllText(temporary, body, new UTF8Encoding(false));
        if (File.Exists(target)) File.Replace(temporary, target, null);
        else File.Move(temporary, target);
    }

    private static bool PlayerIsRunning(string scope)
    {
        try { using (var ready = EventWaitHandle.OpenExisting(@"Local\StarwardPlayer.Running."+scope)) return true; }
        catch (WaitHandleCannotBeOpenedException) { return false; }
    }

    [STAThread]
    private static int Main(string[] args)
    {
        // A frozen Python parent changes DLL lookup. The game needs Windows'
        // normal search order, not the player's temporary runtime libraries.
        SetDllDirectory(null);
        string playerFolder = Path.GetFullPath(AppDomain.CurrentDomain.BaseDirectory);
        string gameFolder = Path.GetFullPath(Path.Combine(playerFolder, ".."));
        string playerExe = Path.Combine(playerFolder, File.Exists(Path.Combine(playerFolder, "StarwardPlayer.exe")) ? "StarwardPlayer.exe" : "NEW_SWplayer.exe");
        bool embedded = args.Length >= 2 && args[0] == "--player-exe";
        if (embedded)
        {
            playerExe = Path.GetFullPath(args[1]);
            playerFolder = Path.GetDirectoryName(playerExe);
            gameFolder = Path.GetFullPath(Path.Combine(playerFolder, ".."));
            var forwarded = new string[args.Length-2];
            Array.Copy(args, 2, forwarded, 0, forwarded.Length); args = forwarded;
        }
        string gameExe = Path.Combine(gameFolder, "XZYPlay.exe");
        string scope = Scope(playerExe);
        try
        {
            var roots = new HashSet<string>(StringComparer.OrdinalIgnoreCase) { gameFolder };
            try
            {
                var config = new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(File.ReadAllText(Path.Combine(playerFolder,"profile","new_swplayer_config.json")));
                object sources;
                if (config.TryGetValue("log_sources", out sources))
                    foreach (object source in (System.Collections.IEnumerable)sources)
                    {
                        var entry = source as Dictionary<string,object>; object value;
                        if (entry != null && entry.TryGetValue("game_root",out value) && value is string && Path.IsPathRooted((string)value)) roots.Add(Path.GetFullPath((string)value));
                    }
            }
            catch (Exception) { }
            if (args.Length > 0)
            {
                string supplied = Path.GetFullPath(args[0]);
                if ((Path.GetFileName(supplied).Equals("XZYPlay.exe",StringComparison.OrdinalIgnoreCase) || Path.GetFileName(supplied).Equals("XzyjpLauncher.exe",StringComparison.OrdinalIgnoreCase)) && File.Exists(supplied))
                    gameExe = supplied;
            }
            else if (!File.Exists(gameExe))
                foreach (string candidate in roots)
                    if (File.Exists(Path.Combine(candidate,"XZYPlay.exe"))) { gameExe=Path.Combine(candidate,"XZYPlay.exe"); break; }
            gameFolder = Path.GetDirectoryName(gameExe);
            if (args.Length > 0 && !String.Equals(Path.GetFullPath(args[0]), gameExe, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("The launcher did not receive the expected Starward executable.");
            if (!File.Exists(gameExe)) throw new FileNotFoundException("Starward's XZYPlay.exe could not be found.");
            Process game;
            bool startedGame = false;
            using (var closePlayer = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\StarwardPlayer.Close." + scope))
            {
                using (var startup = new Mutex(false, @"Local\StarwardWithBGM.Start." + scope))
                {
                    bool locked = false;
                    try
                    {
                        try { locked = startup.WaitOne(TimeSpan.FromSeconds(15)); }
                        catch (AbandonedMutexException) { locked = true; }
                        if (!locked) throw new TimeoutException("Another Starward launch is still starting.");
                        closePlayer.Reset();
                        game = FindRunning(gameExe);
                        if (game == null)
                        {
                            var arguments = new StringBuilder();
                            for (int i = 1; i < args.Length; i++)
                            {
                                if (i > 1) arguments.Append(' ');
                                arguments.Append(Quote(args[i]));
                            }
                            game = Process.Start(new ProcessStartInfo(gameExe, arguments.ToString())
                            { WorkingDirectory = gameFolder, UseShellExecute = false });
                            startedGame = true;
                        }
                        try
                        {
                            WriteSession(playerFolder, game, gameExe);
                            using (Process existing = FindRunning(playerExe))
                            {
                                if ((embedded ? !PlayerIsRunning(scope) : existing == null) && File.Exists(playerExe))
                                {
                                    var start = new ProcessStartInfo(playerExe,
                                        "--game-pid " + game.Id.ToString(CultureInfo.InvariantCulture))
                                    { WorkingDirectory = playerFolder, UseShellExecute = false };
                                    start.EnvironmentVariables["PYINSTALLER_RESET_ENVIRONMENT"] = "1";
                                    using (Process player = Process.Start(start))
                                    {
                                        try { player.WaitForInputIdle(2500); }
                                        catch (InvalidOperationException) { }
                                    }
                                }
                            }
                        }
                        catch (Exception error)
                        {
                            try { Directory.CreateDirectory(Path.Combine(playerFolder,"profile","diagnostics")); File.AppendAllText(Path.Combine(playerFolder, "profile","diagnostics","game-launcher.log"),
                                DateTime.Now.ToString("s") + " Player: " + error.Message + Environment.NewLine); } catch { }
                        }
                    }
                    finally { if (locked) startup.ReleaseMutex(); }
                }
                using (game)
                {
                    game.WaitForExit();
                    // A quick new game launch owns the newer player session.
                    using (Process currentGame = FindRunning(gameExe))
                        if (currentGame == null) closePlayer.Set();
                    // .NET Framework cannot always retrieve ExitCode from a
                    // Process found by enumeration rather than started here.
                    return startedGame ? game.ExitCode : 0;
                }
            }
        }
        catch (Exception error)
        {
            try { Directory.CreateDirectory(Path.Combine(playerFolder,"profile","diagnostics")); File.AppendAllText(Path.Combine(playerFolder,"profile","diagnostics","game-launcher.log"), error.ToString()+Environment.NewLine); } catch { }
            if (Environment.GetEnvironmentVariable("STARWARD_PLAYER_HEADLESS") != "1")
                MessageBox.Show(error.Message, "Starward Player", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
