// Dump decompiled C for the functions holding the given addresses.
// Usage: -postScript DumpC.java 0x1E53182 0x1E6F2FE ...
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionManager;
import ghidra.util.task.ConsoleTaskMonitor;

public class DumpC extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args == null || args.length == 0) {
            println("// usage: DumpC.java <addr> ...");
            return;
        }
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        ConsoleTaskMonitor mon = new ConsoleTaskMonitor();
        FunctionManager fm = currentProgram.getFunctionManager();
        for (String a : args) {
            String h = a.startsWith("0x") || a.startsWith("0X") ? a.substring(2) : a;
            Address addr = toAddr(Long.parseLong(h, 16));
            Function fn = fm.getFunctionContaining(addr);
            if (fn == null) fn = fm.getFunctionAt(addr);
            if (fn == null) { println("// no function at " + a); continue; }
            println("// ===== " + fn.getName() + " @ " + fn.getEntryPoint());
            DecompileResults res = ifc.decompileFunction(fn, 120, mon);
            if (res != null && res.decompileCompleted()) {
                println(res.getDecompiledFunction().getC());
            } else {
                println("// decompile failed: " + (res == null ? "null" : res.getErrorMessage()));
            }
        }
    }
}
