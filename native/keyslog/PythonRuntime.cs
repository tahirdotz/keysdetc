using System;
using System.IO;
using System.Runtime.InteropServices;

internal static class PythonRuntime
{
    private static IntPtr _push;
    private static IntPtr _submit;
    private static bool _ready;

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr LoadLibrary(string lpFileName);
    [DllImport("python311.dll", CharSet = CharSet.Unicode, CallingConvention = CallingConvention.Cdecl)]
    private static extern void Py_SetPythonHomeW(string home);
    [DllImport("python311.dll", CharSet = CharSet.Unicode, CallingConvention = CallingConvention.Cdecl)]
    private static extern void Py_SetPath(string path);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void Py_Initialize();
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int PyRun_SimpleString(
        [MarshalAs(UnmanagedType.LPStr)] string code);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern IntPtr PyImport_AddModule(
        [MarshalAs(UnmanagedType.LPStr)] string name);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern IntPtr PyObject_GetAttrString(IntPtr obj,
        [MarshalAs(UnmanagedType.LPStr)] string name);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern IntPtr PyLong_FromLong(int value);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern IntPtr PyLong_FromLongLong(long value);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern IntPtr PyUnicode_FromString(
        [MarshalAs(UnmanagedType.LPStr)] string value);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern IntPtr PyObject_CallFunctionObjArgs(IntPtr callable,
        IntPtr arg1, IntPtr arg2, IntPtr arg3, IntPtr arg4, IntPtr arg5,
        IntPtr arg6, IntPtr terminator);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int PyGILState_Ensure();
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void PyGILState_Release(int state);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void Py_DecRef(IntPtr obj);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void PyErr_Print();

    public static bool Start(string baseDir)
    {
        if (_ready) return true;
        string runtime = Path.Combine(baseDir, "python-runtime");
        string dll = Path.Combine(runtime, "python311.dll");
        if (LoadLibrary(dll) == IntPtr.Zero) return false;
        Py_SetPythonHomeW(runtime);
        Py_SetPath(runtime + ";" + Path.Combine(runtime, "Lib") + ";" +
                   Path.Combine(runtime, "DLLs") + ";" +
                   Path.Combine(runtime, "Lib", "site-packages"));
        Py_Initialize();
        string config = Path.Combine(baseDir, "agent.yaml");
        string arg = File.Exists(config) ? "'" + config.Replace("\\", "\\\\").Replace("'", "\\'") + "'" : "None";
        if (PyRun_SimpleString("import keysdetc.agent.embedded as _ke; _ke.start(" + arg + ")") != 0)
        {
            PyErr_Print();
            return false;
        }
        IntPtr main = PyImport_AddModule("__main__");
        IntPtr module = PyObject_GetAttrString(main, "_ke");
        if (module == IntPtr.Zero) { PyErr_Print(); return false; }
        _push = PyObject_GetAttrString(module, "push");
        _submit = PyObject_GetAttrString(module, "submit_block");
        Py_DecRef(module);
        if (_push == IntPtr.Zero || _submit == IntPtr.Zero) { PyErr_Print(); return false; }
        _ready = true;
        return true;
    }

    public static void Push(long timestampNs, int vk, int scan, int flags, int wparam)
    {
        if (!_ready) return;
        int gil = PyGILState_Ensure();
        IntPtr a = PyLong_FromLongLong(timestampNs);
        IntPtr b = PyLong_FromLong(vk);
        IntPtr c = PyLong_FromLong(scan);
        IntPtr d = PyLong_FromLong(flags);
        IntPtr e = PyLong_FromLong(wparam);
        IntPtr result = PyObject_CallFunctionObjArgs(_push, a, b, c, d, e,
                                                      IntPtr.Zero, IntPtr.Zero);
        if (result == IntPtr.Zero) PyErr_Print();
        else Py_DecRef(result);
        Py_DecRef(a); Py_DecRef(b); Py_DecRef(c); Py_DecRef(d); Py_DecRef(e);
        PyGILState_Release(gil);
    }

    public static void SubmitBlock(string path)
    {
        if (!_ready) return;
        int gil = PyGILState_Ensure();
        IntPtr arg = PyUnicode_FromString(path);
        IntPtr result = PyObject_CallFunctionObjArgs(_submit, arg, IntPtr.Zero,
                                                      IntPtr.Zero, IntPtr.Zero,
                                                      IntPtr.Zero, IntPtr.Zero,
                                                      IntPtr.Zero);
        if (result == IntPtr.Zero) PyErr_Print();
        else Py_DecRef(result);
        Py_DecRef(arg);
        PyGILState_Release(gil);
    }
}
