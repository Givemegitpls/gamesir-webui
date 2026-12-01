// Add the stock's RAM-resident block as a second memory block.
// Usage (preScript): AddRamBlock.java <file> <srcOffsetHex> <lenHex> <destAddrHex> <name>
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.mem.Memory;
import ghidra.program.model.mem.MemoryBlock;

import java.io.File;
import java.io.RandomAccessFile;

public class AddRamBlock extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        if (a == null || a.length < 5) {
            println("// usage: AddRamBlock.java <file> <srcOffsetHex> <lenHex> <destAddrHex> <name>");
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
        MemoryBlock blk = mem.getBlock(addr);
        if (blk != null) {
            println("// block already at " + addr + ": " + blk.getName());
            return;
        }
        blk = mem.createInitializedBlock(name, addr, len, (byte) 0, monitor, false);
        mem.setBytes(addr, buf);
        println("// added block " + name + " at " + addr + " len 0x" + Integer.toHexString(len));
    }
}
