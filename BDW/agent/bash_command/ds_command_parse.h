//
// Created by lychee on 25-2-8.
//

#ifndef BDW_CLE_DS_COMMAND_PARSE_H
#define BDW_CLE_DS_COMMAND_PARSE_H
#include <iostream>
#include <vector>
#include <string>
#include <regex>
#include <algorithm>
#include <cstring>

namespace command_ds{
    using namespace std;

    struct Result {
        bool is_sensitive;
        vector<string> ips;
        vector<string> filenames;
    };

    vector<string> split_command_args(const string& cmd) {
        vector<string> args;
        string current_arg;
        bool in_single_quote = false;
        bool in_double_quote = false;
        bool escape = false;

        for (char c : cmd) {
            if (escape) {
                current_arg += c;
                escape = false;
            } else {
                if (c == '\\') {
                    escape = true;
                } else if (in_double_quote) {
                    if (c == '"') {
                        in_double_quote = false;
                    } else {
                        current_arg += c;
                    }
                } else if (in_single_quote) {
                    if (c == '\'') {
                        in_single_quote = false;
                    } else {
                        current_arg += c;
                    }
                } else {
                    if (c == ' ' || c == '\t') {
                        if (!current_arg.empty()) {
                            args.push_back(current_arg);
                            current_arg.clear();
                        }
                    } else if (c == '\'') {
                        in_single_quote = true;
                    } else if (c == '"') {
                        in_double_quote = true;
                    } else {
                        current_arg += c;
                    }
                }
            }
        }

        if (!current_arg.empty()) {
            args.push_back(current_arg);
        }

        return args;
    }

    string get_basename(const string& command) {
        size_t last_slash = command.find_last_of('/');
        if (last_slash == string::npos) {
            return command;
        } else {
            return command.substr(last_slash + 1);
        }
    }

    bool is_valid_ip(const string& host) {
        static const regex ip_pattern(R"(^(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$)");
        return regex_match(host, ip_pattern);
    }

    string extract_host_from_url(const string& url) {
        static const regex pattern(R"(^(?:https?://)?([^/?#:]+)(?::\d+)?)");
        smatch match;
        if (regex_search(url, match, pattern) && match.size() >= 2) {
            return match[1];
        }
        return "";
    }

    string extract_filename_from_url(const string& url) {
        static const regex pattern(R"([^/?#]+(?=[^/]*$))");
        smatch match;
        if (regex_search(url, match, pattern) && !match.empty()) {
            return match[0];
        }
        return "";
    }

    void process_wget(const vector<string>& args, Result& result) {
        bool next_is_output = false;
        for (size_t i = 1; i < args.size(); ++i) {
            const string& arg = args[i];
            if (next_is_output) {
                result.filenames.push_back(arg);
                next_is_output = false;
                continue;
            }
            if (arg == "-O" || arg == "--output-document") {
                next_is_output = true;
            } else if (arg.find("--output-document=") == 0) {
                result.filenames.push_back(arg.substr(18));
            } else if (arg.find("-O=") == 0) {
                result.filenames.push_back(arg.substr(3));
            } else if (arg[0] == '-') {
                continue;
            } else {
                string host = extract_host_from_url(arg);
                if (is_valid_ip(host)) {
                    result.ips.push_back(host);
                }
                if (result.filenames.empty()) {
                    string filename = extract_filename_from_url(arg);
                    if (!filename.empty()) {
                        result.filenames.push_back(filename);
                    }
                }
            }
        }
    }

    void process_curl(const vector<string>& args, Result& result) {
        bool next_is_output = false;
        bool use_remote_name = false;
        for (size_t i = 1; i < args.size(); ++i) {
            const string& arg = args[i];
            if (next_is_output) {
                result.filenames.push_back(arg);
                next_is_output = false;
                continue;
            }
            if (arg == "-o") {
                next_is_output = true;
            } else if (arg == "-O") {
                use_remote_name = true;
            } else if (arg.find("-o=") == 0) {
                result.filenames.push_back(arg.substr(3));
            } else if (arg[0] == '-') {
                continue;
            } else {
                string host = extract_host_from_url(arg);
                if (is_valid_ip(host)) {
                    result.ips.push_back(host);
                }
                if (use_remote_name || result.filenames.empty()) {
                    string filename = extract_filename_from_url(arg);
                    if (!filename.empty()) {
                        result.filenames.push_back(filename);
                    }
                    use_remote_name = false;
                }
            }
        }
    }

    void process_openssl(const vector<string>& args, Result& result) {
        bool in_s_client = false;
        for (size_t i = 1; i < args.size(); ++i) {
            const string& arg = args[i];
            if (arg == "s_client") {
                in_s_client = true;
            } else if (in_s_client && arg == "-connect") {
                if (i + 1 < args.size()) {
                    string host_port = args[++i];
                    size_t colon = host_port.find(':');
                    string host = host_port.substr(0, colon);
                    if (is_valid_ip(host)) {
                        result.ips.push_back(host);
                    }
                }
            }
        }
    }

    void process_nc(const vector<string>& args, Result& result) {
        for (size_t i = 1; i < args.size(); ++i) {
            const string& arg = args[i];
            if (arg[0] == '-') {
                continue;
            } else {
                if (is_valid_ip(arg)) {
                    result.ips.push_back(arg);
                }
                break;
            }
        }
    }



    Result analyze_args(const vector<string>& args) {
        Result result;
        result.is_sensitive = false;


        if (args.empty()) {
            return result;
        }

        string basename = get_basename(args[0]);
        if (basename != "wget" && basename != "curl" && basename != "openssl" && basename != "nc") {
            return result;
        }

        result.is_sensitive = true;

        if (basename == "wget") {
            process_wget(args, result);
        } else if (basename == "curl") {
            process_curl(args, result);
        } else if (basename == "openssl") {
            process_openssl(args, result);
        } else if (basename == "nc") {
            process_nc(args, result);
        }

        return result;
    }
    Result analyze_command(const string& cmd) { return analyze_args(split_command_args(cmd)); }
};
#endif //BDW_CLE_DS_COMMAND_PARSE_H
