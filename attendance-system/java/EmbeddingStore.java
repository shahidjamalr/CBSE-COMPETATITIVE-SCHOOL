import java.io.*;
import java.nio.file.*;
import java.util.LinkedHashMap;
import java.util.Map;

/** Small local prototype roster. Stores vectors, not photographs. Never commit data/. */
public final class EmbeddingStore {
    private static final Path FILE = Path.of("data", "embeddings.bin");
    private static final int VERSION = 2;
    private static final int MAX_PEOPLE = 10000;
    private final Map<String, Student> entries = new LinkedHashMap<>();

    public record Student(String roll, String name, float[] vector) {}

    public EmbeddingStore() throws IOException {
        if (!Files.exists(FILE)) return;
        try (DataInputStream in = new DataInputStream(Files.newInputStream(FILE))) {
            int version = in.readInt();
            if (version != 1 && version != VERSION) throw new IOException("Unknown embedding file version");
            int count = in.readInt();
            if (count < 0 || count > MAX_PEOPLE) throw new IOException("Invalid roster size");
            for (int i = 0; i < count; i++) {
                String roll, name;
                if (version == 1) {
                    // Older preview stored a single label such as "0001/shahid jamal".
                    String label = in.readUTF();
                    int slash = label.indexOf('/');
                    roll = slash > 0 ? label.substring(0, slash).trim() : label.trim();
                    name = slash > 0 ? label.substring(slash + 1).trim() : label.trim();
                } else {
                    roll = in.readUTF();
                    name = in.readUTF();
                }
                int length = in.readInt();
                if (!valid(roll) || !valid(name) || length != 128 || entries.containsKey(roll)) {
                    throw new IOException("Invalid roster entry");
                }
                float[] vector = new float[length];
                for (int j = 0; j < length; j++) vector[j] = in.readFloat();
                entries.put(roll, new Student(roll, name, vector));
            }
            if (in.read() != -1) throw new IOException("Unexpected data after roster");
        }
    }

    private static boolean valid(String text) {
        return !text.isBlank() && text.length() <= 80 && text.chars().noneMatch(Character::isISOControl);
    }

    public Map<String, Student> entries() { return entries; }

    public void add(String roll, String name, float[] vector) throws IOException {
        if (!valid(roll) || !valid(name))
            throw new IllegalArgumentException("Roll number and name must each be 1–80 printable characters");
        if (vector.length != 128 || entries.containsKey(roll) || entries.size() >= MAX_PEOPLE)
            throw new IllegalArgumentException("Duplicate roll number or invalid vector");
        Files.createDirectories(FILE.getParent());
        Path temp = Files.createTempFile(FILE.getParent(), "embeddings-", ".tmp");
        try {
            try (DataOutputStream out = new DataOutputStream(Files.newOutputStream(temp))) {
                out.writeInt(VERSION);
                out.writeInt(entries.size() + 1);
                for (Student student : entries.values()) write(out, student);
                write(out, new Student(roll, name, vector));
            }
            try {
                Files.setPosixFilePermissions(temp, java.nio.file.attribute.PosixFilePermissions.fromString("rw-------"));
            } catch (UnsupportedOperationException ignored) { /* Non-POSIX filesystem. */ }
            Files.move(temp, FILE, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
            entries.put(roll, new Student(roll, name, vector.clone()));
        } finally {
            Files.deleteIfExists(temp);
        }
    }

    private static void write(DataOutputStream out, Student student) throws IOException {
        out.writeUTF(student.roll());
        out.writeUTF(student.name());
        out.writeInt(student.vector().length);
        for (float value : student.vector()) out.writeFloat(value);
    }
}
