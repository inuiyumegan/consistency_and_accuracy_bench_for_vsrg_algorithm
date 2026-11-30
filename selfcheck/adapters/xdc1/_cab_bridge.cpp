// xdc1 CAB-VA 常驻服务桥接。
//
// 直接复用 xdc1.cpp 的库接口（XDC1_NO_MAIN 抑制其 main），因此每次评测只做
// 解析 + 计算，不付进程启动代价——否则 SP 维度测到的是 fork/exec 而不是算法。
//
// 协议（CAB-VA 规范 6.2 节，换行分隔 JSON）：
//   基准 -> 桥接:  {"id": 1, "file": "/path/to/map.osu"}
//   桥接 -> 基准:  {"id": 1, "difficulty": 14.28, "status": "ok"}
//   基准 -> 桥接:  {"id": 2, "op": "overhead"}          -> {"overhead_ms": 0.0}
//
// 路径里的非 ASCII 字符会被 JSON 转义成 \uXXXX，必须完整解码后再 open，
// 否则中文路径一律 "cannot open"。

#define XDC1_NO_MAIN
#include "xdc1.cpp"

#include <cstdio>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>

namespace {

void append_utf8(std::string& out, unsigned cp) {
    if (cp < 0x80) {
        out += static_cast<char>(cp);
    } else if (cp < 0x800) {
        out += static_cast<char>(0xC0 | (cp >> 6));
        out += static_cast<char>(0x80 | (cp & 0x3F));
    } else if (cp < 0x10000) {
        out += static_cast<char>(0xE0 | (cp >> 12));
        out += static_cast<char>(0x80 | ((cp >> 6) & 0x3F));
        out += static_cast<char>(0x80 | (cp & 0x3F));
    } else {
        out += static_cast<char>(0xF0 | (cp >> 18));
        out += static_cast<char>(0x80 | ((cp >> 12) & 0x3F));
        out += static_cast<char>(0x80 | ((cp >> 6) & 0x3F));
        out += static_cast<char>(0x80 | (cp & 0x3F));
    }
}

int hex4(const std::string& s, size_t i) {
    int v = 0;
    for (size_t k = 0; k < 4 && i + k < s.size(); ++k) {
        const char c = s[i + k];
        v <<= 4;
        if (c >= '0' && c <= '9') v |= c - '0';
        else if (c >= 'a' && c <= 'f') v |= c - 'a' + 10;
        else if (c >= 'A' && c <= 'F') v |= c - 'A' + 10;
        else return -1;
    }
    return v;
}

// 取一行 JSON 对象里某个键的字符串值（含完整反转义）。
std::string json_string(const std::string& line, const std::string& key) {
    const std::string needle = "\"" + key + "\"";
    size_t p = line.find(needle);
    if (p == std::string::npos) return "";
    p = line.find(':', p + needle.size());
    if (p == std::string::npos) return "";
    ++p;
    while (p < line.size() && (line[p] == ' ' || line[p] == '\t')) ++p;
    if (p >= line.size() || line[p] != '"') {
        // 非字符串（数字/布尔）：读到分隔符为止。
        const size_t e = line.find_first_of(",}", p);
        return line.substr(p, e == std::string::npos ? std::string::npos : e - p);
    }
    ++p;
    std::string out;
    while (p < line.size() && line[p] != '"') {
        if (line[p] != '\\') {
            out += line[p++];
            continue;
        }
        ++p;
        if (p >= line.size()) break;
        const char esc = line[p++];
        switch (esc) {
            case 'n': out += '\n'; break;
            case 't': out += '\t'; break;
            case 'r': out += '\r'; break;
            case 'b': out += '\b'; break;
            case 'f': out += '\f'; break;
            case '/': out += '/'; break;
            case '"': out += '"'; break;
            case '\\': out += '\\'; break;
            case 'u': {
                int cp = hex4(line, p);
                if (cp < 0) break;
                p += 4;
                // 代用对：high surrogate + \u low surrogate
                if (cp >= 0xD800 && cp <= 0xDBFF && p + 5 < line.size() &&
                    line[p] == '\\' && line[p + 1] == 'u') {
                    const int lo = hex4(line, p + 2);
                    if (lo >= 0xDC00 && lo <= 0xDFFF) {
                        p += 6;
                        cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
                    }
                }
                append_utf8(out, static_cast<unsigned>(cp));
                break;
            }
            default: out += esc; break;
        }
    }
    return out;
}

// 把任意字符串写成 JSON 字面量（错误信息里可能有引号/反斜杠）。
std::string json_escape(const std::string& s) {
    std::string out;
    for (char c : s) {
        switch (c) {
            case '"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (static_cast<unsigned char>(c) < 0x20) {
                    char buf[8];
                    std::snprintf(buf, sizeof(buf), "\\u%04x", c);
                    out += buf;
                } else {
                    out += c;
                }
        }
    }
    return out;
}

}  // namespace

int main() {
    std::ios::sync_with_stdio(false);
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        const std::string id = json_string(line, "id");
        const std::string id_json = id.empty() ? "null" : id;
        if (json_string(line, "op") == "overhead") {
            std::printf("{\"id\": %s, \"status\": \"ok\", \"overhead_ms\": 0.0}\n", id_json.c_str());
            std::fflush(stdout);
            continue;
        }
        const std::string file = json_string(line, "file");
        try {
            std::ifstream f(file, std::ios::binary);
            if (!f) throw std::runtime_error("cannot open " + file);
            const std::string text((std::istreambuf_iterator<char>(f)),
                                   std::istreambuf_iterator<char>());
            if (text.find("[HitObjects]") == std::string::npos)
                throw std::runtime_error("no [HitObjects] section");
            std::istringstream in(text);
            const std::vector<chart::RawNote> raw = chart::parse_osu(in);
            if (raw.empty()) throw std::runtime_error("the chart has no notes");
            const xdc1::Analysis a = xdc1::analyse(chart::notes_at(raw, 1.0));
            std::printf("{\"id\": %s, \"difficulty\": %.4f, \"status\": \"ok\"}\n",
                        id_json.c_str(), a.rating);
        } catch (const std::exception& e) {
            std::printf("{\"id\": %s, \"status\": \"error\", \"error\": \"%s\"}\n",
                        id_json.c_str(), json_escape(e.what()).c_str());
        }
        std::fflush(stdout);
    }
    return 0;
}
