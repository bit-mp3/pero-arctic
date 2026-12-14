using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;

namespace ArcticSetup
{
    // Match desktop_launcher.py so the public app and its shortcut share
    // a taskbar identity, separate from other editions of the editor.
    internal static class Shortcut
    {
        internal const string AppId = "Pero.Arctic.Desktop";

        [ComImport, Guid("00021401-0000-0000-C000-000000000046")]
        private class ShellLink {}

        [ComImport, Guid("000214F9-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        private interface IShellLinkW
        {
            void GetPath(IntPtr path, int max, IntPtr find, uint flags);
            void GetIDList(out IntPtr list);
            void SetIDList(IntPtr list);
            void GetDescription(IntPtr value, int max);
            void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string value);
            void GetWorkingDirectory(IntPtr value, int max);
            void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string value);
            void GetArguments(IntPtr value, int max);
            void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string value);
            void GetHotkey(out ushort key);
            void SetHotkey(ushort key);
            void GetShowCmd(out int cmd);
            void SetShowCmd(int cmd);
            void GetIconLocation(IntPtr file, int max, out int index);
            void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string file, int index);
            void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string path, uint unused);
            void Resolve(IntPtr window, uint flags);
            void SetPath([MarshalAs(UnmanagedType.LPWStr)] string file);
        }

        [StructLayout(LayoutKind.Sequential, Pack = 4)]
        private struct PropertyKey
        {
            public Guid Format;
            public uint Id;
        }

        [StructLayout(LayoutKind.Explicit, Size = 24)]
        private struct StringVariant
        {
            [FieldOffset(0)] public ushort Type;
            [FieldOffset(8)] public IntPtr Text;
        }

        [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        private interface IPropertyStore
        {
            void GetCount(out uint count);
            void GetAt(uint i, out PropertyKey key);
            void GetValue(ref PropertyKey key, out StringVariant value);
            void SetValue([In] ref PropertyKey key, [In] ref StringVariant value);
            void Commit();
        }

        internal static void Create(string target, string destination)
        {
            SafePath.Check(target);
            SafePath.Check(destination);
            if (!File.Exists(target) || SafePath.Exists(destination)) throw SafePath.Unsafe();
            IShellLinkW shell = (IShellLinkW)new ShellLink();
            try
            {
                shell.SetPath(target);
                shell.SetWorkingDirectory(Path.GetDirectoryName(target));
                shell.SetIconLocation(target, 0);
                shell.SetDescription("Перо Arctic");
                var key = new PropertyKey { Format = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), Id = 5 };
                var value = new StringVariant { Type = (ushort)VarEnum.VT_LPWSTR, Text = Marshal.StringToCoTaskMemUni(AppId) };
                try
                {
                    var store = (IPropertyStore)shell;
                    store.SetValue(ref key, ref value);
                    store.Commit();
                    ((IPersistFile)shell).Save(destination, true);
                }
                finally { Marshal.FreeCoTaskMem(value.Text); }
            }
            finally { Marshal.FinalReleaseComObject(shell); }
        }
    }
}
