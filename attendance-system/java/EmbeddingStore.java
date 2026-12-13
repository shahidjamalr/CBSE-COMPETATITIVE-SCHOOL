import java.io.*;
import java.nio.file.*;
import java.util.LinkedHashMap;
import java.util.Map;

/** Small local prototype roster. Stores vectors, not photographs. Never commit data/. */
public final class EmbeddingStore {
    private static final Path FILE = Path.of("data", "embeddings.bin");
    private static final int VERSION = 1;
    private static final int MAX_PEOPLE = 10000;
    private final Map<String, float[]> entries = new LinkedHashMap<>();

    public EmbeddingStore() throws IOException {
        if (!Files.exists(FILE)) return;
        try (DataInputStream in = new DataInputStream(Files.newInputStream(FILE))) {
            if (in.readInt() != VERSION) throw new IOException("Unknown embedding file version");
            int count = in.readInt();
            if (count < 0 || count > MAX_PEOPLE) throw new IOException("Invalid roster size");
            for (int i = 0; i < count; i++) {
                String id = in.readUTF();
                int length = in.readInt();
                if (id.isBlank() || id.length() > 80 || length != 128 || entries.containsKey(id)) {
                    throw new IOException("Invalid roster entry");
                }
                float[] vector = new float[length];
                for (int j = 0; j < length; j++) vector[j] = in.readFloat();
                entries.put(id, vector);
            }
            if (in.read() != -1) throw new IOException("Unexpected data after roster");
        }
    }

    public Map<String, float[]> entries() { return entries; }

    public void add(String id, float[] vector) throws IOException {
        if (id.isBlank() || id.length() > 80 || id.chars().anyMatch(Character::isISOControl))
            throw new IllegalArgumentException("Use an ID or name of 1–80 printable characters");
        if (vector.length != 128 || entries.containsKey(id) || entries.size() >= MAX_PEOPLE)
            throw new IllegalArgumentException("Duplicate ID or invalid vector");
        Files.createDirectories(FILE.getParent());
        Path temp = Files.createTempFile(FILE.getParent(), "embeddings-", ".tmp");
        try {
            try (DataOutputStream out = new DataOutputStream(Files.newOutputStream(temp))) {
                out.writeInt(VERSION);
                out.writeInt(entries.size() + 1);
                for (Map.Entry<String, float[]> entry : entries.entrySet()) write(out, entry.getKey(), entry.getValue());
                write(out, id, vector);
            }
            try {
                Files.setPosixFilePermissions(temp, java.nio.file.attribute.PosixFilePermissions.fromString("rw-------"));
            } catch (UnsupportedOperationException ignored) { /* Non-POSIX filesystem. */ }
            Files.move(temp, FILE, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
            entries.put(id, vector.clone());
        } finally {
            Files.deleteIfExists(temp);
        }
    }

    private static void write(DataOutputStream out, String id, float[] vector) throws IOException {
        out.writeUTF(id);
        out.writeInt(vector.length);
        for (float value : vector) out.writeFloat(value);
    }
}
