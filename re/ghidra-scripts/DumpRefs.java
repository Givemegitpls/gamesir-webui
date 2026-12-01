// Decompile every function that references the given addresses.
// Usage: -postScript DumpRefs.java 0x1FCEC 0x1FCED 0x1FCEE
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionManager;
import ghidra.program.model.symbol.Reference;
import ghidra.util.task.ConsoleTaskMonitor;

import java.util.LinkedHashSet;
import java.util.Set;

public class DumpRefs extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        ConsoleTaskMonitor mon = new ConsoleTaskMonitor();
        FunctionManager fm = currentProgram.getFunctionManager();
        Set<String> seen = new LinkedHashSet<>();
        for (String a : args) {
            String h = a.startsWith("0x") || a.startsWith("0X") ? a.substring(2) : a;
            Address addr = toAddr(Long.parseLong(h, 16));
            println("// ##### references to " + a);
            Reference[] refs = getReferencesTo(addr);
            for (Reference r : refs) {
                Address from = r.getFromAddress();
                Function fn = fm.getFunctionContaining(from);
                println("//   " + from + "  " + r.getReferenceType() + "  in " +
                        (fn == null ? "<no function>" : fn.getName() + "@" + fn.getEntryPoint()));
                if (fn != null) seen.add(fn.getEntryPoint().toString());
            }
        }
        for (String ep : seen) {
            Address addr = toAddr(Long.parseLong(ep.substring(2), 16));
            Function fn = fm.getFunctionContaining(addr);
            if (fn == null) continue;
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
