// List memory blocks and function count.
import ghidra.app.script.GhidraScript;
import ghidra.program.model.mem.MemoryBlock;

public class ListBlocks extends GhidraScript {
    @Override
    public void run() throws Exception {
        for (MemoryBlock b : currentProgram.getMemory().getBlocks()) {
            println("// block " + b.getName() + " " + b.getStart() + ".." + b.getEnd() +
                    " init=" + b.isInitialized() + " exec=" + b.isExecute());
        }
        println("// functions: " + currentProgram.getFunctionManager().getFunctionCount());
    }
}
