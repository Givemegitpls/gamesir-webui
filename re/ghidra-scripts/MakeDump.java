// Create functions at the given addresses (disassembling first if needed) and dump their C.
// Usage: -postScript MakeDump.java 0x1E4F404 ...
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.cmd.disassemble.DisassembleCommand;
import ghidra.app.cmd.function.CreateFunctionCmd;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionManager;
import ghidra.util.task.ConsoleTaskMonitor;

public class MakeDump extends GhidraScript {
    @Override
    public void run() throws Exception {
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        ConsoleTaskMonitor mon = new ConsoleTaskMonitor();
        FunctionManager fm = currentProgram.getFunctionManager();
        for (String a : getScriptArgs()) {
            String h = a.startsWith("0x") || a.startsWith("0X") ? a.substring(2) : a;
            Address addr = toAddr(Long.parseLong(h, 16));
            Function fn = fm.getFunctionAt(addr);
            if (fn == null) {
                DisassembleCommand dis = new DisassembleCommand(addr, null, true);
                dis.applyTo(currentProgram, mon);
                CreateFunctionCmd mk = new CreateFunctionCmd(addr);
                mk.applyTo(currentProgram, mon);
                fn = fm.getFunctionAt(addr);
            }
            if (fn == null) { println("// no function at " + a); continue; }
            println("// ===== " + fn.getName() + " @ " + fn.getEntryPoint());
            DecompileResults res = ifc.decompileFunction(fn, 180, mon);
            if (res != null && res.decompileCompleted()) {
                println(res.getDecompiledFunction().getC());
            } else {
                println("// decompile failed: " + (res == null ? "null" : res.getErrorMessage()));
            }
        }
    }
}
