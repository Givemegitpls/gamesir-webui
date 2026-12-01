// Add the stock's RAM-resident block at 0 and run auto-analysis over the whole program.
// Usage: -postScript AddRamAndAnalyze.java <file> <srcOffsetHex> <lenHex> <destAddrHex> <name>
import ghidra.app.script.GhidraScript;
import ghidra.app.plugin.core.analysis.AutoAnalysisManager;
import ghidra.program.model.address.Address;
import ghidra.program.model.mem.Memory;
import ghidra.program.model.mem.MemoryBlock;

import java.io.File;
import java.io.RandomAccessFile;

public class AddRamAndAnalyze extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        if (a == null || a.length < 5) {
            println("// usage: AddRamAndAnalyze.java <file> <srcOffsetHex> <lenHex> <destAddrHex> <name>");
            return;
        }
        File f = new File(a[0]);
        long src = Long.parseLong(a[1].replace("0x", ""), 16);
        int len = (int) Long.parseLong(a[2].replace("0x", ""), 16);
        long dst = Long.parseLong(a[3].replace("0x", ""), 16);
        String name = a[4];

        byte[] buf = new byte[len];
        try (RandomAccessFile raf = new RandomAccessFile(f, "r")) {
            raf.seek(src);
            raf.readFully(buf);
        }
        Memory mem = currentProgram.getMemory();
        Address addr = toAddr(dst);
        if (mem.getBlock(addr) == null) {
            MemoryBlock blk = mem.createInitializedBlock(name, addr, len, (byte) 0, monitor, false);
            mem.setBytes(addr, buf);
            blk.setRead(true);
            blk.setWrite(true);
            blk.setExecute(true);
            println("// added block " + name + " at " + addr + " len 0x" + Integer.toHexString(len) + " exec");
        } else {
            MemoryBlock blk = mem.getBlock(addr);
            blk.setExecute(true);
            println("// block already present at " + addr + ", execute set");
        }
        AutoAnalysisManager aam = AutoAnalysisManager.getAnalysisManager(currentProgram);
        aam.startAnalysis(monitor);
        println("// analysis done, functions: " + currentProgram.getFunctionManager().getFunctionCount());
    }
}
