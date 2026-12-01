// Dump decompiled C of every function into a directory (M2 index).
// Usage: -postScript DumpAll.java <outDir>
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import ghidra.util.task.ConsoleTaskMonitor;

import java.io.File;
import java.io.PrintWriter;

public class DumpAll extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args == null || args.length < 1) {
            println("// usage: DumpAll.java <outDir>");
            return;
        }
        File dir = new File(args[0]);
        dir.mkdirs();
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        ConsoleTaskMonitor mon = new ConsoleTaskMonitor();
        FunctionIterator it = currentProgram.getFunctionManager().getFunctions(true);
        int n = 0, ok = 0;
        while (it.hasNext() && !mon.isCancelled()) {
            Function fn = it.next();
            n++;
            String ep = fn.getEntryPoint().toString();
            String name = fn.getName();
            String safe = name.replaceAll("[^A-Za-z0-9_.-]", "_");
            File out = new File(dir, ep + "_" + safe + ".c");
            try (PrintWriter pw = new PrintWriter(out, "UTF-8")) {
                pw.println("// " + name + " @ " + ep + " size=" + fn.getBody().getNumAddresses());
                DecompileResults res = ifc.decompileFunction(fn, 120, mon);
                if (res != null && res.decompileCompleted()) {
                    pw.println(res.getDecompiledFunction().getC());
                    ok++;
                } else {
                    pw.println("// decompile failed: " + (res == null ? "null" : res.getErrorMessage()));
                }
            } catch (Exception e) {
                println("// " + ep + ": " + e);
            }
        }
        println("// dumped " + n + " functions, " + ok + " decompiled, into " + dir);
    }
}
