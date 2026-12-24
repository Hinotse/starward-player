using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;

internal static class UpdateHelper
{
    private const string Repository = "Hinotse/starward-player";
    private static readonly JavaScriptSerializer Json = new JavaScriptSerializer { MaxJsonLength = 2097152 };
    private static readonly UTF8Encoding Utf8 = new UTF8Encoding(false);

    private sealed class UpdateFailure : Exception
    {
        public readonly string Code;
        public UpdateFailure(string code, string message) : base(message) { Code = code; }
    }

    private sealed class Client : WebClient
    {
        protected override WebRequest GetWebRequest(Uri address)
        {
            WebRequest request = base.GetWebRequest(address);
            request.Timeout = 30000;
            var http = request as HttpWebRequest;
            if (http != null) http.ReadWriteTimeout = 30000;
            return request;
        }
    }

    private static Dictionary<string, object> Object(object value)
    {
        var result = value as Dictionary<string, object>;
        if (result == null) throw new UpdateFailure("invalid_release", "Invalid update metadata.");
        return result;
    }

    private static string Text(Dictionary<string, object> data, string key)
    {
        object value;
        if (!data.TryGetValue(key, out value) || !(value is string))
            throw new UpdateFailure("invalid_release", "Missing update metadata: " + key);
        return (string)value;
    }

    private static void WriteJson(string path, object value)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(path)));
        string temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        File.WriteAllText(temporary, Json.Serialize(value), Utf8);
        if (File.Exists(path)) File.Replace(temporary, path, null);
        else File.Move(temporary, path);
    }

    private static Dictionary<string, object> ReadJson(string path)
    {
        return Object(Json.DeserializeObject(File.ReadAllText(path, Encoding.UTF8)));
    }

    private static string Digest(byte[] bytes)
    {
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant();
    }

    private static string DigestFile(string path)
    {
        using (var stream = File.OpenRead(path))
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
    }

    private static string StableVersion(string value)
    {
        if (value.StartsWith("v", StringComparison.Ordinal)) value = value.Substring(1);
        if (!Regex.IsMatch(value, @"^\d+\.\d+\.\d+$"))
            throw new UpdateFailure("invalid_release", "Only stable versioned releases are supported.");
        new Version(value);
        return value;
    }

    private static byte[] Download(string address, int limit)
    {
        using (var client = new Client())
        {
            client.Headers[HttpRequestHeader.UserAgent] = "Starward-Player-Updater";
            client.Headers[HttpRequestHeader.Accept] = "application/vnd.github+json";
            using (Stream input = client.OpenRead(address))
            using (var output = new MemoryStream())
            {
                byte[] buffer = new byte[81920]; int count;
                while ((count = input.Read(buffer, 0, buffer.Length)) > 0)
                {
                    if (output.Length + count > limit) throw new UpdateFailure("invalid_package", "The update exceeds the size limit.");
                    output.Write(buffer, 0, count);
                }
                return output.ToArray();
            }
        }
    }

    private static void ValidateAssetUrl(string address, string tag, string filename)
    {
        string expected = "https://github.com/" + Repository + "/releases/download/" + tag + "/" + filename;
        if (!String.Equals(address, expected, StringComparison.Ordinal))
            throw new UpdateFailure("invalid_release", "Unexpected update download location.");
    }

    private static Dictionary<string, object> Check()
    {
        var release = Object(Json.DeserializeObject(Utf8.GetString(Download(
            "https://api.github.com/repos/" + Repository + "/releases/latest", 2097152))));
        if (Convert.ToBoolean(release["draft"]) || Convert.ToBoolean(release["prerelease"]))
            throw new UpdateFailure("invalid_release", "The release is not stable.");
        string version = StableVersion(Text(release, "tag_name"));
        string tag = "v" + version;
        string zipName = "StarwardPlayer-" + tag + "-win-x64.zip";
        string zipUrl = null, sumsUrl = null;
        foreach (object entry in (object[])release["assets"])
        {
            var asset = Object(entry);
            string name = Text(asset, "name");
            if (name == zipName) zipUrl = Text(asset, "browser_download_url");
            if (name == "SHA256SUMS.txt") sumsUrl = Text(asset, "browser_download_url");
        }
        if (zipUrl == null || sumsUrl == null)
            throw new UpdateFailure("missing_assets", "The release does not contain a Windows package and checksum.");
        ValidateAssetUrl(zipUrl, tag, zipName);
        ValidateAssetUrl(sumsUrl, tag, "SHA256SUMS.txt");
        return new Dictionary<string, object> {
            {"status", "ok"}, {"repository", Repository}, {"version", version}, {"tag", tag},
            {"name", Text(release, "name")}, {"notes", Text(release, "body")},
            {"url", "https://github.com/"+Repository+"/releases/tag/"+tag},
            {"zip_name", zipName}, {"zip_url", zipUrl}, {"checksum_url", sumsUrl}
        };
    }

    private static string Target(string path)
    {
        string target = Path.GetFullPath(path).TrimEnd(Path.DirectorySeparatorChar);
        if (Directory.Exists(Path.Combine(target,".git")) || File.Exists(Path.Combine(target,".git")))
            throw new UpdateFailure("not_installed", "A source checkout cannot be updated in place.");
        if ((!File.Exists(Path.Combine(target, "StarwardPlayer.exe")) && !File.Exists(Path.Combine(target, "NEW_SWplayer.exe"))) ||
            InstalledVersion(target) == null)
            throw new UpdateFailure("not_installed", "Updates require a complete Starward Player folder.");
        return target;
    }

    private static string InstalledVersion(string target)
    {
        try
        {
            var info = FileVersionInfo.GetVersionInfo(PlayerPath(target));
            if (info.ProductName == "Starward Player") return StableVersion(info.ProductVersion);
        }
        catch (Exception) { }
        string marker = Path.Combine(target,"VERSION");
        return File.Exists(marker) ? StableVersion(File.ReadAllText(marker).Trim()) : null;
    }

    private static string PlayerPath(string target)
    {
        return Path.Combine(target, File.Exists(Path.Combine(target, "StarwardPlayer.exe")) ? "StarwardPlayer.exe" : "NEW_SWplayer.exe");
    }

    private static void Under(string root, string path)
    {
        string prefix = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        if (!Path.GetFullPath(path).StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
            throw new UpdateFailure("invalid_package", "An update path escapes its target directory.");
    }

    private static string Destination(string name, string target)
    {
        if (name == "StarwardPlayer.exe") return Path.GetFileName(PlayerPath(target));
        // All other components now live inside the single executable.
        return null;
    }

    private static Dictionary<string, object> VerifyPackage(string zipPath, string stage, string version)
    {
        string prefix = "StarwardPlayer-v" + StableVersion(version) + "-win-x64/";
        Directory.CreateDirectory(stage);
        var entries = new Dictionary<string, ZipArchiveEntry>(StringComparer.OrdinalIgnoreCase);
        using (var archive = ZipFile.OpenRead(zipPath))
        {
            long total = 0;
            foreach (ZipArchiveEntry entry in archive.Entries)
            {
                string full = entry.FullName.Replace('\\', '/');
                if (full == prefix) continue;
                if (!full.StartsWith(prefix, StringComparison.Ordinal)) throw new UpdateFailure("invalid_package", "Unexpected archive root.");
                string name = full.Substring(prefix.Length);
                if (name.Length == 0 || name.Length > 128 || !Regex.IsMatch(name, @"^[A-Za-z0-9_][A-Za-z0-9_.-]*[A-Za-z0-9]$") || name != Path.GetFileName(name) || name.Contains("/") ||
                    name.Contains(":") || name == "." || name == ".." || ((entry.ExternalAttributes >> 16) & 0xf000) == 0xa000)
                    throw new UpdateFailure("invalid_package", "Unsafe archive entry.");
                if (entries.ContainsKey(name)) throw new UpdateFailure("invalid_package", "Duplicate archive entry.");
                total += entry.Length;
                if (entries.Count >= 128 || total > 67108864 || entry.Length > 16777216)
                    throw new UpdateFailure("invalid_package", "Archive exceeds its limits.");
                entries.Add(name, entry);
            }
            ZipArchiveEntry manifestEntry;
            if (!entries.TryGetValue("release-manifest.json", out manifestEntry))
                throw new UpdateFailure("invalid_package", "The release manifest is missing.");
            Dictionary<string, object> manifest;
            using (var stream = manifestEntry.Open())
            using (var reader = new StreamReader(stream, Encoding.UTF8))
                manifest = Object(Json.DeserializeObject(reader.ReadToEnd()));
            if (Text(manifest, "product") != "Starward Player" || Text(manifest, "platform") != "windows-x64" ||
                Text(manifest, "version") != version)
                throw new UpdateFailure("invalid_package", "The manifest does not match this update.");
            var declared = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (object item in (object[])manifest["files"])
            {
                var file = Object(item); string name = Text(file, "path"), hash = Text(file, "sha256");
                ZipArchiveEntry entry;
                if (!declared.Add(name) || !entries.TryGetValue(name, out entry) || !Regex.IsMatch(hash, "^[0-9a-f]{64}$"))
                    throw new UpdateFailure("invalid_package", "Invalid manifest entry.");
                string output = Path.Combine(stage, name); Under(stage, output);
                entry.ExtractToFile(output, false);
                if (DigestFile(output) != hash) throw new UpdateFailure("checksum_mismatch", "A package file did not match its manifest.");
            }
            if (entries.Count != declared.Count+1 || !declared.Contains("StarwardPlayer.exe") ||
                !declared.Contains("VERSION"))
                throw new UpdateFailure("invalid_package", "The update is incomplete or contains undeclared files.");
            if (File.ReadAllText(Path.Combine(stage, "VERSION")).Trim() != version)
                throw new UpdateFailure("invalid_package", "The package version is inconsistent.");
            WriteJson(Path.Combine(stage, "release-manifest.json"), manifest);
            return manifest;
        }
    }

    private static Dictionary<string, object> Prepare(string releasePath, string targetPath)
    {
        string target = Target(targetPath);
        var release = ReadJson(releasePath);
        if (Text(release, "repository") != Repository) throw new UpdateFailure("invalid_release", "Unexpected repository.");
        string version = StableVersion(Text(release, "version")), tag = "v"+version;
        string zipName = Text(release, "zip_name");
        if (zipName != "StarwardPlayer-"+tag+"-win-x64.zip")
            throw new UpdateFailure("invalid_release", "Unexpected update package name.");
        string zipUrl = Text(release, "zip_url"), checksumUrl = Text(release, "checksum_url");
        ValidateAssetUrl(zipUrl, tag, zipName); ValidateAssetUrl(checksumUrl, tag, "SHA256SUMS.txt");
        string sums = Utf8.GetString(Download(checksumUrl, 65536));
        string checksum = null;
        foreach (string line in sums.Split('\n'))
        {
            Match match = Regex.Match(line.Trim(), @"^([0-9a-fA-F]{64})\s+\*?(.+)$");
            if (match.Success && match.Groups[2].Value == zipName)
            {
                if (checksum != null) throw new UpdateFailure("invalid_release", "Duplicate checksum entry.");
                checksum = match.Groups[1].Value.ToLowerInvariant();
            }
        }
        if (checksum == null) throw new UpdateFailure("missing_assets", "No package checksum was provided.");
        byte[] bytes = Download(zipUrl, 33554432);
        if (Digest(bytes) != checksum) throw new UpdateFailure("checksum_mismatch", "The downloaded update checksum is incorrect.");
        string job = Path.Combine(target, "profile", "updates", Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(job);
        string zipPath = Path.Combine(job, zipName); File.WriteAllBytes(zipPath, bytes);
        string stage = Path.Combine(job, "package");
        VerifyPackage(zipPath, stage, version);
        return new Dictionary<string, object> { {"status", "ready"}, {"version", version}, {"target", target},
            {"job", job}, {"stage", stage}, {"zip", zipPath}, {"sha256", checksum} };
    }

    private static Process FindRunning(string executable)
    {
        foreach (Process process in Process.GetProcessesByName(Path.GetFileNameWithoutExtension(executable)))
        {
            try { if (!process.HasExited && String.Equals(process.MainModule.FileName, executable, StringComparison.OrdinalIgnoreCase)) return process; }
            catch (Exception) { }
            process.Dispose();
        }
        return null;
    }

    private static bool GameRunning(string target)
    {
        var roots = new HashSet<string>(StringComparer.OrdinalIgnoreCase) { Directory.GetParent(target).FullName };
        try
        {
            var config = ReadJson(Path.Combine(target, "profile", "new_swplayer_config.json"));
            object sources;
            if (config.TryGetValue("log_sources", out sources))
                foreach (object source in (object[])sources)
                {
                    object root;
                    if (Object(source).TryGetValue("game_root", out root) && root is string && Path.IsPathRooted((string)root))
                        roots.Add(Path.GetFullPath((string)root));
                }
        }
        catch (Exception) { } // The expected adjacent game folder remains available as a fallback.
        foreach (string root in roots)
            foreach (string name in new[] { "XZYPlay.exe", "XzyjpLauncher.exe" })
                using (Process game = FindRunning(Path.Combine(root, name))) if (game != null) return true;
        return false;
    }

    private static string UpdateMutexName(string target)
    {
        return @"Local\StarwardPlayer.Update."+Digest(Utf8.GetBytes(target.ToLowerInvariant())).Substring(0,24);
    }

    private static bool UpdateRunning(string target)
    {
        Mutex gate;
        if (!Mutex.TryOpenExisting(UpdateMutexName(target), out gate)) return false;
        gate.Dispose();
        return true;
    }

    private static void Apply(string planPath, int parentPid)
    {
        var plan = ReadJson(planPath); string target = Target(Text(plan, "target"));
        string job = Text(plan, "job"), stage = Text(plan, "stage"), zipPath = Text(plan, "zip");
        Under(Path.Combine(target, "profile", "updates"), job); Under(job, planPath); Under(job, stage); Under(job, zipPath);
        string resultPath = Path.Combine(target, "profile", "update-status.json");
        try
        {
            string version = StableVersion(Text(plan, "version"));
            if (DigestFile(zipPath) != Text(plan, "sha256")) throw new UpdateFailure("checksum_mismatch", "The cached update was changed.");
            string verified = Path.Combine(job, "apply-"+Guid.NewGuid().ToString("N"));
            var manifest = VerifyPackage(zipPath, verified, version);
            WriteJson(resultPath, new { status = "waiting", version = version });
            while (GameRunning(target)) Thread.Sleep(500);
            WriteJson(resultPath, new { status = "closing", version = version });
            if (parentPid > 0)
            {
                try
                {
                    using (Process parent = Process.GetProcessById(parentPid))
                    {
                        if (!parent.HasExited && !String.Equals(parent.MainModule.FileName, PlayerPath(target), StringComparison.OrdinalIgnoreCase))
                            throw new UpdateFailure("invalid_target", "The waiting process is not the installed player.");
                        if (!parent.WaitForExit(30000)) throw new UpdateFailure("player_running", "The player did not finish closing.");
                    }
                }
                catch (ArgumentException) { }
                catch (InvalidOperationException) { } // The player exited between the process queries.
            }
            using (Process companion = FindRunning(Path.Combine(target, "StarwardWithBGM.exe")))
                if (companion != null && !companion.WaitForExit(10000)) throw new UpdateFailure("game_running", "The game launcher is still active.");
            // A one-file build has a bootloader parent and a Python child.
            // Wait for both, including temporary-runtime cleanup, before copying.
            DateTime deadline = DateTime.UtcNow.AddSeconds(15);
            while (true)
            {
                using (Process player = FindRunning(PlayerPath(target))) if (player == null) break;
                if (DateTime.UtcNow > deadline) throw new UpdateFailure("player_running", "The player is still running.");
                Thread.Sleep(100);
            }
            if (GameRunning(target)) throw new UpdateFailure("game_running", "The game was reopened before installation.");
            string installedVersion = InstalledVersion(target);
            if (installedVersion != null && new Version(installedVersion) >= new Version(version))
                throw new UpdateFailure("already_current", "This version is already installed.");
            string backup = Path.Combine(target, "Backup-before-update-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+"-"+Guid.NewGuid().ToString("N").Substring(0,8));
            Directory.CreateDirectory(backup);
            var files = new List<Dictionary<string, object>>();
            foreach (object item in (object[])manifest["files"])
            {
                var entry = Object(item); string name = Text(entry, "path"), destination = Destination(name, target);
                if (destination == null) continue;
                string output = Path.Combine(target, destination); Under(target, output);
                bool existed = File.Exists(output);
                if (existed) File.Copy(output, Path.Combine(backup, destination), false);
                files.Add(new Dictionary<string, object> { {"name", destination}, {"source", Path.Combine(verified,name)}, {"existed", existed} });
            }
            WriteJson(Path.Combine(backup, "files.json"), files);
            var changed = new List<Dictionary<string, object>>();
            try
            {
                WriteJson(resultPath, new { status = "installing", version = version });
                foreach (var file in files)
                {
                    string output = Path.Combine(target,Text(file,"name"));
                    string pending = Path.Combine(target,".player-update-"+Guid.NewGuid().ToString("N")+".tmp");
                    try
                    {
                        File.Copy(Text(file,"source"), pending, false);
                        if (File.Exists(output)) File.Replace(pending, output, null);
                        else File.Move(pending, output);
                        changed.Add(file);
                    }
                    finally { if (File.Exists(pending)) File.Delete(pending); }
                }
            }
            catch
            {
                foreach (var file in changed.AsEnumerable().Reverse())
                {
                    string output = Path.Combine(target,Text(file,"name")); Under(target, output);
                    if (Convert.ToBoolean(file["existed"])) File.Copy(Path.Combine(backup,Text(file,"name")), output, true);
                    else if (File.Exists(output)) File.Delete(output);
                }
                throw;
            }
            WriteJson(resultPath, new { status = "installed", version = version, backup = backup });
            object restart;
            if (plan.TryGetValue("restart", out restart) && Convert.ToBoolean(restart))
            {
                var start = new ProcessStartInfo(PlayerPath(target)) { WorkingDirectory = target, UseShellExecute = false };
                start.EnvironmentVariables["PYINSTALLER_RESET_ENVIRONMENT"] = "1";
                Process.Start(start);
            }
        }
        catch (Exception error)
        {
            var known = error as UpdateFailure;
            WriteJson(resultPath, new { status = "error", code = known == null ? "install_failed" : known.Code, message = error.Message });
            throw;
        }
    }

    [STAThread]
    private static int Main(string[] args)
    {
        var options = new Dictionary<string,string>(); string output = null;
        try
        {
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            for (int i = 0; i < args.Length; i++)
            {
                if (!args[i].StartsWith("--")) throw new ArgumentException("Invalid update option.");
                string key=args[i]; options[key] = i+1<args.Length && !args[i+1].StartsWith("--") ? args[++i] : "true";
            }
            options.TryGetValue("--output", out output);
            if (options.ContainsKey("--check")) WriteJson(output, Check());
            else if (options.ContainsKey("--status"))
            {
                string target = Target(options["--target"]);
                WriteJson(output, new { status = "ok", game_running = GameRunning(target),
                    update_running = UpdateRunning(target), installed_version = InstalledVersion(target) });
            }
            else if (options.ContainsKey("--download")) WriteJson(output, Prepare(options["--release"],options["--target"]));
            else if (options.ContainsKey("--apply"))
            {
                string target = Target(Text(ReadJson(options["--plan"]), "target"));
                bool created;
                using (var gate = new Mutex(true, UpdateMutexName(target), out created))
                {
                    if (!created) throw new UpdateFailure("update_in_progress", "An update is already waiting or installing.");
                    try { Apply(options["--plan"], options.ContainsKey("--parent-pid") ? Int32.Parse(options["--parent-pid"]) : 0); }
                    finally { gate.ReleaseMutex(); }
                }
            }
            else if (options.ContainsKey("--verify"))
            {
                VerifyPackage(options["--zip"], options["--stage"], StableVersion(options["--version"]));
                WriteJson(output, new { status = "verified" });
            }
            else throw new ArgumentException("Unknown update operation.");
            return 0;
        }
        catch (Exception error)
        {
            var known = error as UpdateFailure;
            if (output != null) try { WriteJson(output, new { status = "error", code = known == null ? "network_error" : known.Code, message = error.Message }); } catch { }
            return 1;
        }
    }
}
