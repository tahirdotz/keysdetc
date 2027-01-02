using System;
using System.IO;
using System.Runtime.InteropServices;

internal static class PythonRuntimeInitTest
{
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr LoadLibrary(string path);
    [DllImport("python311.dll", EntryPoint = "Py_SetPythonHome",
        CharSet = CharSet.Unicode, CallingConvention = CallingConvention.Cdecl)]
    private static extern void Py_SetPythonHome(string home);
    [DllImport("python311.dll", CharSet = CharSet.Unicode, CallingConvention = CallingConvention.Cdecl)]
    private static extern void Py_SetPath(string path);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void Py_Initialize();
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern IntPtr PyEval_SaveThread();
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int PyGILState_Ensure();
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void Py_Finalize();

    private static int Main()
    {
        string runtime = Path.GetFullPath(@"dist\KeySDetc\python-runtime");
        if (LoadLibrary(Path.Combine(runtime, "python311.dll")) == IntPtr.Zero) return 2;
        Py_SetPythonHome(runtime);
        Py_SetPath(runtime + ";" + Path.Combine(runtime, "Lib") + ";" +
                   Path.Combine(runtime, "DLLs") + ";" +
                   Path.Combine(runtime, "Lib", "site-packages"));
        Py_Initialize();
        PyEval_SaveThread();
        PyGILState_Ensure();
        Py_Finalize();
        return 0;
    }
}
