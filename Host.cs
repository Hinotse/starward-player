using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

internal static class Host
{
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr LoadLibraryEx(string name, IntPtr file, uint flags);
    [DllImport("kernel32.dll", CharSet = CharSet.Ansi, SetLastError = true)]
    private static extern IntPtr GetProcAddress(IntPtr module, string name);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    private static extern bool SetDllDirectory(string path);

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate void SetString(IntPtr value);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate void Initialize();
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate void SetArgv(int count, IntPtr args, int updatePath);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int RunString([MarshalAs(UnmanagedType.LPStr)] string code, IntPtr flags);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int FinalizePython();

    private static T Export<T>(IntPtr module, string name) where T : class
    {
        IntPtr address = GetProcAddress(module, name);
        if (address == IntPtr.Zero) throw new InvalidOperationException("Missing Python entry point: " + name);
        return Marshal.GetDelegateForFunctionPointer(address, typeof(T)) as T;
    }

    private static string PythonString(string value)
    {
        StringBuilder escaped = new StringBuilder("'");
        foreach (char ch in value)
        {
            if (ch == '\\' || ch == '\'') escaped.Append('\\').Append(ch);
            else if (ch < 32 || ch > 126) escaped.Append("\\u").Append(((int)ch).ToString("x4"));
            else escaped.Append(ch);
        }
        return escaped.Append('\'').ToString();
    }

    [STAThread]
    private static int Main(string[] args)
    {
        string folder = AppDomain.CurrentDomain.BaseDirectory;
        Mutex instance = null;
        try
        {
            bool diagnostic = Array.Exists(args, value => value == "--inspect" || value == "--self-test" || value == "--check-ui" || value == "--preview-ui");
            if (!diagnostic)
            {
                bool created;
                instance = new Mutex(true, @"Local\StarwardPlayer", out created);
                if (!created) { instance.Dispose(); instance = null; return 0; }
            }
            string configuredPlayer = File.ReadAllText(Path.Combine(folder, "original-player.txt")).Trim();
            string player = Path.GetFullPath(Path.IsPathRooted(configuredPlayer) ? configuredPlayer : Path.Combine(folder, configuredPlayer));
            string runtime = Path.Combine(player, "_internal");
            string library = Path.Combine(runtime, "python311.dll");
            if (!File.Exists(library)) throw new FileNotFoundException("The original NEW-SWplayer Python runtime could not be found.", library);
            SetDllDirectory(runtime);
            IntPtr module = LoadLibraryEx(library, IntPtr.Zero, 8);
            if (module == IntPtr.Zero) throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            IntPtr home = Marshal.StringToHGlobalUni(runtime);
            IntPtr path = Marshal.StringToHGlobalUni(folder + ";" + Path.Combine(runtime, "base_library.zip") + ";" + runtime);
            IntPtr program = Marshal.StringToHGlobalUni(typeof(Host).Assembly.Location);
            Export<SetString>(module, "Py_SetPythonHome")(home);
            Export<SetString>(module, "Py_SetPath")(path);
            Export<SetString>(module, "Py_SetProgramName")(program);
            Export<Initialize>(module, "Py_Initialize")();
            IntPtr argv = Marshal.AllocHGlobal((args.Length + 1) * IntPtr.Size);
            for (int i = 0; i <= args.Length; i++)
                Marshal.WriteIntPtr(argv, i * IntPtr.Size, Marshal.StringToHGlobalUni(i == 0 ? Path.Combine(folder, "bootstrap.py") : args[i - 1]));
            Export<SetArgv>(module, "PySys_SetArgvEx")(args.Length + 1, argv, 0);
            string script = Path.Combine(folder, "bootstrap.py");
            string code = "__file__=" + PythonString(script) + ";exec(compile(open(__file__,encoding='utf-8').read(),__file__,'exec'))";
            int result = Export<RunString>(module, "PyRun_SimpleStringFlags")(code, IntPtr.Zero);
            Export<FinalizePython>(module, "Py_FinalizeEx")();
            return result == 0 ? 0 : 1;
        }
        catch (Exception error)
        {
            try { File.WriteAllText(Path.Combine(folder, "launch-error.txt"), error.ToString()); } catch { }
            return 1;
        }
        finally
        {
            if (instance != null) { instance.ReleaseMutex(); instance.Dispose(); }
        }
    }
}
