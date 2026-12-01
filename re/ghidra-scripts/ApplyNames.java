// Apply function names from an sdkmatch TSV (stock addr, how, ratio, len, name).
// Only rows with ratio >= threshold are applied; existing FUN_ names are renamed.
// Usage: -postScript ApplyNames.java <matches.tsv> [minRatio]
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionManager;
import ghidra.program.model.symbol.SourceType;

import java.io.BufferedReader;
import java.io.FileReader;

public class ApplyNames extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args == null || args.length < 1) {
            println("// usage: ApplyNames.java <matches.tsv> [minRatio]");
            return;
        }
        double min = args.length > 1 ? Double.parseDouble(args[1]) : 0.85;
        FunctionManager fm = currentProgram.getFunctionManager();
        int applied = 0, missing = 0, low = 0;
        try (BufferedReader br = new BufferedReader(new FileReader(args[0]))) {
            String line;
            while ((line = br.readLine()) != null) {
                String[] f = line.split("\t");
                if (f.length < 5) continue;
                double ratio;
                try { ratio = Double.parseDouble(f[2]); } catch (Exception e) { continue; }
                if (ratio < min) { low++; continue; }
                Address addr = toAddr(Long.parseLong(f[0].replace("0x", ""), 16));
                Function fn = fm.getFunctionAt(addr);
                if (fn == null) fn = fm.getFunctionContaining(addr);
                if (fn == null) { missing++; continue; }
                String name = f[4].replaceAll("[^A-Za-z0-9_.$]", "_");
                if (name.isEmpty()) continue;
                try {
                    fn.setName("sdk_" + name, SourceType.IMPORTED);
                    applied++;
                } catch (Exception e) {
                    println("// rename " + addr + ": " + e);
                }
            }
        }
        println("// names applied: " + applied + ", low ratio skipped: " + low + ", no function: " + missing);
    }
}
