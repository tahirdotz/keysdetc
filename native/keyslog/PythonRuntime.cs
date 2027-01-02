using System;
using System.IO;
using System.Runtime.InteropServices;

internal static class PythonRuntime
{
    private static IntPtr _push;
    private static IntPtr _submit;
    private static IntPtr _stop;
    private static IntPtr _deleteData;
    private static IntPtr _isPaused;
    private static IntPtr _setPaused;
    private static bool _ready;

    public static bool Ready { get { return _ready; } }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr LoadLibrary(string lpFileName);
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
    private static extern void Py_Finalize();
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
    private static extern IntPtr PyTuple_New(int size);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int PyTuple_SetItem(IntPtr tuple, int index, IntPtr item);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern IntPtr PyObject_Call(IntPtr callable, IntPtr args, IntPtr kwargs);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int PyObject_IsTrue(IntPtr obj);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int PyGILState_Ensure();
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void PyGILState_Release(int state);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void Py_DecRef(IntPtr obj);
    [DllImport("python311.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void PyErr_Print();

    public static bool Start(string baseDir, string configPath)
    {
        if (_ready) return true;
        string runtime = Path.Combine(baseDir, "python-runtime");
        string dll = Path.Combine(runtime, "python311.dll");
        if (LoadLibrary(dll) == IntPtr.Zero) return false;
        Py_SetPythonHome(runtime);
        Py_SetPath(runtime + ";" + Path.Combine(runtime, "Lib") + ";" +
                   Path.Combine(runtime, "DLLs") + ";" +
                   Path.Combine(runtime, "Lib", "site-packages"));
        Py_Initialize();
        PyEval_SaveThread();
        int gil = PyGILState_Ensure();
        string config = configPath;
        if (string.IsNullOrEmpty(config)) config = Path.Combine(baseDir, "agent.yaml");
        string arg = File.Exists(config) ? "'" + config.Replace("\\", "\\\\").Replace("'", "\\'") + "'" : "None";
        if (PyRun_SimpleString("import keysdetc.agent.embedded as _ke; _ke_start_result = _ke.start(" + arg + ")") != 0)
        {
            PyErr_Print();
            PyGILState_Release(gil);
            return false;
        }
        IntPtr main = PyImport_AddModule("__main__");
        IntPtr startResult = PyObject_GetAttrString(main, "_ke_start_result");
        if (startResult == IntPtr.Zero || PyObject_IsTrue(startResult) == 0)
        {
            if (startResult != IntPtr.Zero) Py_DecRef(startResult);
            PyGILState_Release(gil);
            return false;
        }
        Py_DecRef(startResult);
        IntPtr module = PyObject_GetAttrString(main, "_ke");
        if (module == IntPtr.Zero)
        {
            PyErr_Print();
            PyGILState_Release(gil);
            return false;
        }
        _push = PyObject_GetAttrString(module, "push");
        _submit = PyObject_GetAttrString(module, "submit_block");
        _stop = PyObject_GetAttrString(module, "stop");
        _deleteData = PyObject_GetAttrString(module, "delete_data");
        _isPaused = PyObject_GetAttrString(module, "is_paused");
        _setPaused = PyObject_GetAttrString(module, "set_paused");
        Py_DecRef(module);
        if (_push == IntPtr.Zero || _submit == IntPtr.Zero || _stop == IntPtr.Zero ||
            _deleteData == IntPtr.Zero || _isPaused == IntPtr.Zero || _setPaused == IntPtr.Zero)
        {
            PyErr_Print();
            PyGILState_Release(gil);
            return false;
        }
        PyGILState_Release(gil);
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
        IntPtr tuple = PyTuple_New(5);
        SetTuple(tuple, 0, a);
        SetTuple(tuple, 1, b);
        SetTuple(tuple, 2, c);
        SetTuple(tuple, 3, d);
        SetTuple(tuple, 4, e);
        IntPtr result = PyObject_Call(_push, tuple, IntPtr.Zero);
        if (result == IntPtr.Zero) PyErr_Print();
        else Py_DecRef(result);
        Py_DecRef(tuple);
        PyGILState_Release(gil);
    }

    public static bool SubmitBlock(string path)
    {
        if (!_ready) return false;
        int gil = PyGILState_Ensure();
        IntPtr arg = PyUnicode_FromString(path);
        IntPtr tuple = PyTuple_New(1);
        SetTuple(tuple, 0, arg);
        IntPtr result = PyObject_Call(_submit, tuple, IntPtr.Zero);
        bool ok = false;
        if (result == IntPtr.Zero) PyErr_Print();
        else
        {
            ok = PyObject_IsTrue(result) != 0;
            Py_DecRef(result);
        }
        Py_DecRef(tuple);
        PyGILState_Release(gil);
        return ok;
    }

    public static bool IsPaused()
    {
        if (!_ready) return false;
        int gil = PyGILState_Ensure();
        IntPtr tuple = PyTuple_New(0);
        IntPtr result = PyObject_Call(_isPaused, tuple, IntPtr.Zero);
        bool paused = false;
        if (result == IntPtr.Zero) PyErr_Print();
        else
        {
            paused = PyObject_IsTrue(result) != 0;
            Py_DecRef(result);
        }
        Py_DecRef(tuple);
        PyGILState_Release(gil);
        return paused;
    }

    public static bool SetPaused(bool paused)
    {
        if (!_ready) return false;
        int gil = PyGILState_Ensure();
        IntPtr arg = PyLong_FromLong(paused ? 1 : 0);
        IntPtr tuple = PyTuple_New(1);
        SetTuple(tuple, 0, arg);
        IntPtr result = PyObject_Call(_setPaused, tuple, IntPtr.Zero);
        bool ok = false;
        if (result == IntPtr.Zero) PyErr_Print();
        else
        {
            ok = PyObject_IsTrue(result) != 0;
            Py_DecRef(result);
        }
        Py_DecRef(tuple);
        PyGILState_Release(gil);
        return ok;
    }

    public static bool DeleteData()
    {
        if (!_ready) return false;
        int gil = PyGILState_Ensure();
        IntPtr tuple = PyTuple_New(0);
        IntPtr result = PyObject_Call(_deleteData, tuple, IntPtr.Zero);
        bool ok = false;
        if (result == IntPtr.Zero) PyErr_Print();
        else
        {
            ok = PyObject_IsTrue(result) != 0;
            Py_DecRef(result);
        }
        Py_DecRef(tuple);
        PyGILState_Release(gil);
        return ok;
    }

    public static void Stop()
    {
        if (!_ready) return;
        int gil = PyGILState_Ensure();
        IntPtr tuple = PyTuple_New(0);
        IntPtr result = PyObject_Call(_stop, tuple, IntPtr.Zero);
        if (result == IntPtr.Zero) PyErr_Print();
        else Py_DecRef(result);
        Py_DecRef(tuple);
        Py_Finalize();
        _ready = false;
    }

    private static void SetTuple(IntPtr tuple, int index, IntPtr item)
    {
        if (PyTuple_SetItem(tuple, index, item) != 0) Py_DecRef(item);
    }
}
