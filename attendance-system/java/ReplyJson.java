import java.util.HashMap;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Reader for GateVision's small JSON object replies, including Flask's escaped names.
 * Arrays and duplicate fields are outside this API's contract and rejected.
 */
final class ReplyJson {
    private static final Pattern NUMBER = Pattern.compile("-?(?:0|[1-9][0-9]*)(?:\\.[0-9]+)?(?:[eE][+-]?[0-9]+)?");
    private final Map<String, Object> fields = new HashMap<>();

    static ReplyJson parse(String source) {
        Reader reader = new Reader(source);
        ReplyJson value = reader.object(0);
        reader.whitespace();
        if (reader.pos != source.length()) throw invalid();
        return value;
    }

    String text(String key) {
        if (fields.get(key) instanceof String s && !s.isBlank()) return s;
        throw invalid();
    }

    String textOr(String key, String fallback) {
        return fields.containsKey(key) ? text(key) : fallback;
    }

    int count(String key) {
        if (fields.get(key) instanceof Long n && n >= 0 && n <= Integer.MAX_VALUE) return n.intValue();
        throw invalid();
    }

    ReplyJson nullableObject(String key) {
        if (!fields.containsKey(key)) throw invalid();
        Object value = fields.get(key);
        if (value == null || value instanceof ReplyJson) return (ReplyJson) value;
        throw invalid();
    }

    private static IllegalStateException invalid() {
        return new IllegalStateException("Unexpected reply from the local GateVision API");
    }

    private static final class Reader {
        final String source;
        int pos;

        Reader(String source) { this.source = source; }

        void whitespace() {
            while (pos < source.length() && " \r\n\t".indexOf(source.charAt(pos)) >= 0) pos++;
        }

        boolean take(char ch) {
            whitespace();
            if (pos >= source.length() || source.charAt(pos) != ch) return false;
            pos++;
            return true;
        }

        ReplyJson object(int depth) {
            if (depth > 8 || !take('{')) throw invalid();
            ReplyJson reply = new ReplyJson();
            if (take('}')) return reply;
            do {
                String key = string();
                if (!take(':') || reply.fields.containsKey(key)) throw invalid();
                reply.fields.put(key, value(depth));
            } while (take(','));
            if (!take('}')) throw invalid();
            return reply;
        }

        Object value(int depth) {
            whitespace();
            if (pos >= source.length()) throw invalid();
            if (source.charAt(pos) == '"') return string();
            if (source.charAt(pos) == '{') return object(depth + 1);
            if (source.startsWith("null", pos)) { pos += 4; return null; }
            if (source.startsWith("true", pos)) { pos += 4; return true; }
            if (source.startsWith("false", pos)) { pos += 5; return false; }
            Matcher number = NUMBER.matcher(source).region(pos, source.length());
            if (!number.lookingAt()) throw invalid();
            pos = number.end();
            String s = number.group();
            try {
                if (s.matches("-?[0-9]+")) return Long.valueOf(s);
                return Double.valueOf(s);
            } catch (NumberFormatException ex) { throw invalid(); }
        }

        String string() {
            if (!take('"')) throw invalid();
            StringBuilder out = new StringBuilder();
            while (pos < source.length()) {
                char ch = source.charAt(pos++);
                if (ch == '"') return out.toString();
                if (ch < 32) throw invalid();
                if (ch != '\\') { out.append(ch); continue; }
                if (pos >= source.length()) throw invalid();
                char escape = source.charAt(pos++);
                if (escape == 'u') {
                    int code = 0;
                    for (int i=0; i<4; i++) {
                        if (pos >= source.length()) throw invalid();
                        int digit = Character.digit(source.charAt(pos++), 16);
                        if (digit < 0) throw invalid();
                        code = 16*code + digit;
                    }
                    out.append((char) code);
                } else {
                    int index = "\"\\/bfnrt".indexOf(escape);
                    if (index < 0) throw invalid();
                    out.append("\"\\/\b\f\n\r\t".charAt(index));
                }
            }
            throw invalid();
        }
    }
}
