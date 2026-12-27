"""Behaviour of the build and service file inspector."""

import json
import shlex
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtWidgets import QPushButton

from qv.app import window as q
from qv.preview.dialogs import AlertDialog
from qv.preview import build_inspector as bi
from qv.preview.launch import _identity
from tests.support.qt import Job, app

MAKEFILE = """\
# build
CC := gcc
export PREFIX ?= /usr
include config.mk
-include local.mk
.PHONY: all test clean
all: main.o
\t$(CC) -o app main.o
test:
\t@echo testing
clean:
\trm -f *.o
%.o: %.c
\t$(CC) -c $<
$(OUT): deps
\ttouch $@
bad;name:
\ttrue
foo: CFLAGS=-O2
"""


class Kinds(unittest.TestCase):
    def test_recognised_names(self):
        kind = bi.kind_of
        for name in ("Makefile", "makefile", "GNUmakefile", "rules.mk", "build.makefile"):
            self.assertEqual(kind(name), "Makefile", name)
        for name in ("Dockerfile", "dockerfile", "Dockerfile.dev", "app.dockerfile"):
            self.assertEqual(kind(name), "Dockerfile", name)
        for name in ("schema.SQL", "schema.ddl", "saved.qry"):
            self.assertEqual(kind(name), "SQL", name)
        self.assertEqual(kind("app.desktop"), "Desktop Entry")
        self.assertEqual(kind("app.service"), "Systemd Unit")
        self.assertIsNone(kind("notes.txt"))


class Analysis(unittest.TestCase):
    def test_named_reexports_use_public_names(self):
        info = bi.analyze("helpers.mjs", "export { internal as read, write } from 'hidden';\n")
        self.assertEqual(dict(info["facts"]), {"Exports": "2"})
        self.assertEqual([r[1] for r in info["outline"]], ["read", "write"])

    def test_shell_multiline_values_and_comments_do_not_become_declarations(self):
        info = bi.analyze(".bashrc", "# don't skip\nexport A='\nexport hidden=value\n'\nexport B=2")
        self.assertEqual([r[1] for r in info["outline"]], ["A", "B"])

    def test_javascript_named_declarations_and_exports_exclude_literals(self):
        text = ("/*\nexport const fake = hidden;\n*/\nexport async function load() {}\n"
                "export const render = (x) => x;\nconst users = [1];\nclass View {}\n"
                "exports.start = hidden;\nconst message = \x60\nexport const hidden = 0;\n\x60;\n")
        for name in ("app.js", "app.jsx", "app.mjs", "app.cjs", "app.ts", "app.tsx"):
            with self.subTest(name=name):
                info = bi.analyze(name, text)
                self.assertEqual(info["kind"], "TypeScript" if name.endswith((".ts", ".tsx")) else "JavaScript")
                self.assertEqual(dict(info["facts"]), {"Functions": "2", "Bindings": "2",
                                                      "Classes": "1", "Exports": "3"})
                self.assertEqual([(r[1], r[4]) for r in info["outline"]],
                                 [("load", 4), ("render", 5), ("users", 6), ("View", 7),
                                  ("start", 8), ("message", 9)])
                self.assertNotIn("hidden", str(info))

    def test_rust_public_items_and_methods(self):
        text = ("// pub fn hidden() {}\npub mod net;\npub struct Client;\nimpl Client {\n"
                "  pub async fn send(&self) {}\n}\npub(crate) enum State {}\nfn main() {}\n")
        info = bi.analyze("app.rs", text)
        self.assertEqual(info["kind"], "Rust")
        self.assertEqual(dict(info["facts"]), {"Modules": "1", "Structs": "1", "Functions": "2",
                                              "Enums": "1", "Public Items": "3"})
        self.assertEqual([(r[1], r[4]) for r in info["outline"]],
                         [("net", 2), ("Client", 3), ("send", 5), ("State", 7), ("main", 8)])

    def test_profiles_show_names_and_options_only(self):
        text = ("# export skip=hidden\nexport TOKEN='hidden'\nHISTSIZE=5000\nalias ll='hidden'\n"
                "function build-it { echo hidden; }\nserve() { :; }\nsetopt autocd\nshopt -s histappend\n")
        for name in (".zshrc", ".bashrc", ".profile", "shell_profile.profile", ".zprofile", ".bash_profile"):
            with self.subTest(name=name):
                info = bi.analyze(name, text)
                self.assertEqual(info["kind"], "Shell Profile")
                self.assertEqual(dict(info["facts"]), {"Exports": "1", "Variables": "1", "Aliases": "1",
                                                      "Functions": "2", "Options": "2"})
                self.assertEqual([(r[1], r[4]) for r in info["outline"]],
                                 [("TOKEN", 2), ("HISTSIZE", 3), ("ll", 4), ("build-it", 5),
                                  ("serve", 6), ("autocd", 7), ("histappend", 8)])
                self.assertNotIn("hidden", str(info))
                self.assertEqual(info["targets"], [])

    def test_config_recognises_ini_and_dotnet_setting_names(self):
        for text, names in (
            ("[App]\npassword=hidden", ["App", "password"]),
            ('<?xml version="1.0"?>\n<configuration><appSettings><add key="Site" value="hidden"/>'
             '</appSettings><connectionStrings><add name="DB" connectionString="hidden"/>'
             '</connectionStrings></configuration>', ["Site", "DB"]),
        ):
            info = bi.analyze("app.config", text)
            self.assertEqual(info["kind"], "Configuration")
            self.assertEqual([r[1] for r in info["outline"]], names)
            self.assertNotIn("hidden", str(info))

    def test_markup_declarations_use_tag_start_lines_without_values(self):
        for name, kind, text, facts, outline in (
            ("x.xsd", "XML Schema", '<xs:schema>\n<xs:element\n name="User"/><xs:complexType/></xs:schema>',
             {"Elements": "1", "Complex Types": "1"}, [("User", 2), ("complexType", 3)]),
            ("x.wsdl", "WSDL", '<definitions>\n<message name="Input"/><operation name="Go"/></definitions>',
             {"Messages": "1", "Operations": "1"}, [("Input", 2), ("Go", 2)]),
            ("x.resx", ".NET Resources", ('<root><!-- <data name="hidden"/> -->\n'
             '<data name="Title"><value>hidden</value></data></root>'), {"Resources": "1"}, [("Title", 2)]),
            ("x.xaml", "XAML", '<Window Title="hidden">\n<Button x:Name="Run" Content="hidden"/></Window>',
             {"Elements": "2"}, [("Window", 1), ("Run", 2)]),
            ("x.dtd", "DTD", ('<!-- <!ELEMENT hidden ANY> -->\n<!ELEMENT note (#PCDATA)>\n'
             '<!ENTITY title SYSTEM "file:///hidden">'), {"Elements": "1", "Entities": "1"},
             [("note", 2), ("title", 3)]),
            ("x.iml", "IntelliJ Module", ('<module><component name="Manager">\n'
             '<sourceFolder url="file:///hidden"/></component></module>'),
             {"Components": "1", "Source Folders": "1"}, [("Manager", 1), ("sourceFolder", 2)]),
            ("x.vcproj", "Visual C++ Project", ('<VisualStudioProject Name="App">\n'
             '<Platform Name="Win32"/><File RelativePath="./hidden"/></VisualStudioProject>'),
             {"Projects": "1", "Platforms": "1", "Files": "1"}, [("App", 1), ("Win32", 2), ("File", 2)]),
        ):
            with self.subTest(name=name):
                info = bi.analyze(name, text)
                self.assertEqual(info["kind"], kind)
                self.assertEqual(dict(info["facts"]), facts)
                self.assertEqual([(r[1], r[4]) for r in info["outline"]], outline)
                self.assertNotIn("hidden", str(info))
                self.assertEqual(info["targets"], [])

    def test_xml_does_not_expand_entities_and_keeps_complete_tags_in_partial_previews(self):
        info = bi.analyze("x.resx", '<!DOCTYPE root [<!ENTITY x "hidden">]><root><data name="&x;"/></root>')
        self.assertEqual(info["outline"], [])
        partial = bi.analyze("x.resx", '<root><data name="Title"/><data name="unfinished')
        self.assertEqual([r[1] for r in partial["outline"]], ["Title"])

    def test_xaml_type_labels_are_bounded(self):
        info = bi.analyze("app.xaml", '<' + 'A' * 5000 + ' Name="View"/>')
        self.assertLessEqual(len(info["outline"][0][2]), bi.MAX_FIELD)

    def test_configuration_outlines_keys_without_displaying_values(self):
        for name, kind in (("app.ini", "INI"), ("app.conf", "Configuration"),
                           (".editorconfig", "EditorConfig"), ("setup.inf", "Setup Information"),
                           ("app.theme", "Windows Theme"), ("app.dsn", "ODBC Data Source")):
            with self.subTest(name=name):
                text = "root = true\n; skip=x\n# skip=y\n[Desktop Entry]\nName = hidden\nExec=hidden\n"
                info = bi.analyze(name, text)
                self.assertEqual(info["kind"], kind)
                self.assertEqual(dict(info["facts"]), {"Sections": "1", "Keys": "3"})
                self.assertEqual([(n, lv, ln) for _, n, _, lv, ln in info["outline"]],
                                 [("root", 0, 1), ("Desktop Entry", 0, 4), ("Name", 1, 5), ("Exec", 1, 6)])
                self.assertNotIn("hidden", str(info))
                self.assertEqual(info["targets"], [])

    def test_format_specific_keys_and_continuations(self):
        for name, kind, text, names in (
            ("settings.reg", "Windows Registry", '[HKEY_CURRENT_USER\\App]\n"Full Name"="hidden"\n@="hidden"',
             ["HKEY_CURRENT_USER\\App", "Full Name", "@"]),
            ("x.properties", "Java Properties", "! note=x\nhost hidden\nkey: hidden\\\n hidden=value\n",
             ["host", "key"]),
            ("build.xcconfig", "Xcode Configuration", "// test=x\nTOKEN[sdk=iphoneos*] = hidden\n",
             ["TOKEN"]),
        ):
            with self.subTest(name=name):
                info = bi.analyze(name, text)
                self.assertEqual(info["kind"], kind)
                self.assertEqual([row[1] for row in info["outline"]], names)
                self.assertEqual(dict(info["facts"])["Keys"], "2" if len(names) > 1 else "1")
                self.assertNotIn("hidden", str(info))

    def test_api_declarations_skip_comments_and_descriptions(self):
        for name, kind, text, facts, outline in (
            ("api.proto", "Protocol Buffers",
             ('syntax = "proto3";\n/*\nmessage Bad {}\n*/\nmessage Person {}\nservice People {\n'
             '  rpc Get(Person) returns (Person);\n}\n'),
             {"Messages": "1", "Services": "1", "RPCs": "1"}, [("Person", 5), ("People", 6), ("Get", 7)]),
            ("api.graphql", "GraphQL",
             '"""\ntype Bad\n"""\ntype Query {\n  type: String\n}\ntype Person { id: ID }\nquery Find { id }\n',
             {"Types": "2", "Queries": "1"}, [("Query", 4), ("Person", 7), ("Find", 8)]),
        ):
            with self.subTest(name=name):
                info = bi.analyze(name, text)
                self.assertEqual(info["kind"], kind)
                self.assertEqual(dict(info["facts"]), facts)
                self.assertEqual([(r[1], r[4]) for r in info["outline"]], outline)
                self.assertEqual(info["targets"], [])

    def test_solution_projects_and_configurations_exclude_paths_and_project_mappings(self):
        text = ('Project("{id}") = "Viewer App", "private\\app.csproj", "{app}"\nEndProject\n'
                'GlobalSection(SolutionConfigurationPlatforms) = preSolution\n'
                '  Debug|Any CPU = Debug|Any CPU\n  Release|Any CPU = Release|Any CPU\nEndGlobalSection\n'
                'GlobalSection(ProjectConfigurationPlatforms) = postSolution\n'
                '  {app}.Debug|Any CPU.ActiveCfg = Debug|Any CPU\nEndGlobalSection')
        info = bi.analyze("sample.sln", text)
        self.assertEqual(info["kind"], "Visual Studio Solution")
        self.assertEqual(dict(info["facts"]), {"Projects": "1", "Configurations": "2"})
        self.assertEqual([(r[1], r[4]) for r in info["outline"]],
                         [("Viewer App", 1), ("Debug|Any CPU", 4), ("Release|Any CPU", 5)])
        self.assertNotIn("private", str(info))

    def test_stylesheet_variables_and_nested_rules_exclude_values_and_comments(self):
        for name, kind, variable in (("x.less", "Less", "@accent"), ("x.scss", "SCSS", "$accent")):
            with self.subTest(name=name):
                text = (f"{variable}: hidden;\n/*\n.bad {{\n*/\n"
                        ".card {\n  padding: 2px;\n  &:hover { color: red; }\n  .title { }\n}\n")
                info = bi.analyze(name, text)
                self.assertEqual(info["kind"], kind)
                self.assertEqual(dict(info["facts"]), {"Variables": "1", "Rules": "3"})
                self.assertEqual([(r[1], r[4]) for r in info["outline"]],
                                 [(variable, 1), (".card", 5), ("&:hover", 7), (".title", 8)])
                self.assertNotIn("hidden", str(info))

    def test_quoted_css_tokens_do_not_open_rules_or_comments(self):
        text = '.card {\n  content: "hidden {";\n  content: \'/*\';\n}\n.title {}\n'
        info = bi.analyze("x.scss", text)
        self.assertEqual([r[1] for r in info["outline"]], [".card", ".title"])

    def test_declaration_counts_continue_after_outline_limit(self):
        info = bi.analyze("x.proto", "message Person {}\n" * (bi.MAX_ROWS + 1))
        self.assertEqual(dict(info["facts"]), {"Messages": str(bi.MAX_ROWS + 1)})
        self.assertEqual(len(info["outline"]), bi.MAX_ROWS)

    def test_windows_paths_do_not_hide_the_next_key(self):
        info = bi.analyze("app.ini", "path=C:\\\npassword=hidden\n")
        self.assertEqual([r[1] for r in info["outline"]], ["path", "password"])

    def test_git_attributes_list_patterns_without_attribute_values(self):
        info = bi.analyze(".gitattributes", "# note\n* text=auto eol=lf\n*.bin filter=hidden\n")
        self.assertEqual(info["kind"], "Git Attributes")
        self.assertEqual(dict(info["facts"]), {"Patterns": "2", "Attributes": "3"})
        self.assertEqual([(r[1], r[4]) for r in info["outline"]], [("*", 2), ("*.bin", 3)])
        self.assertNotIn("hidden", str(info))

    def test_cmake_lists_commands_without_arguments_or_run_actions(self):
        text = "# set(x hidden)\nproject(App)\nSET(secret hidden)\nadd_executable(App main.cpp)\n"
        info = bi.analyze("build.cmake", text)
        self.assertEqual(info["kind"], "CMake")
        self.assertEqual(dict(info["facts"]), {"Commands": "3", "Targets": "1"})
        self.assertEqual([(r[1], r[4]) for r in info["outline"]],
                         [("project", 2), ("SET", 3), ("add_executable", 4)])
        self.assertNotIn("hidden", str(info))
        self.assertEqual(info["targets"], [])

    def test_makefile_targets_variables_and_safe_run_targets(self):
        info = bi.analyze("Makefile", MAKEFILE)
        facts = dict(info["facts"])
        self.assertEqual(facts["Default Target"], "all")
        self.assertEqual(facts["Phony Targets"], "3")
        self.assertEqual(facts["Variables"], "2")
        self.assertEqual(facts["Includes"], "2")
        names = [name for _badge, name, _right, _level, _line in info["outline"]]
        self.assertIn("all", names)
        self.assertIn("CC", names)
        # Pattern, computed, dotted and shell-metacharacter names are never runnable.
        self.assertEqual([t for t, _ in info["targets"]], ["all", "test", "clean"])
        self.assertEqual(dict(info["targets"])["test"], 9)

    def test_dockerfile_stages_ports_and_user(self):
        text = (
            "FROM node:20 AS build\nRUN npm ci \\\n  && npm run build\n"
            "FROM nginx\nEXPOSE 80 443/tcp\nUSER www\nCMD [\"nginx\"]\n"
        )
        info = bi.analyze("Dockerfile", text)
        facts = dict(info["facts"])
        self.assertEqual(facts["Stages"], "2")
        self.assertEqual(facts["Base Images"], "node:20, nginx")
        self.assertEqual(facts["Exposed Ports"], "80, 443/tcp")
        self.assertEqual(facts["Final User"], "www")
        self.assertEqual([(n, l) for _b, n, _r, _lv, l in info["outline"]],
                         [("build", 1), ("nginx", 4)])
        self.assertEqual(info["targets"], [])

    def test_dockerfile_without_user_runs_as_root(self):
        facts = dict(bi.analyze("Dockerfile", "FROM alpine:3\n")["facts"])
        self.assertEqual(facts["Final User"], "root (default)")

    def test_sql_objects_ignore_comments_and_flag_destructive_statements(self):
        text = (
            "-- DROP TABLE commented;\n/* DROP TABLE\n hidden; */\n"
            "CREATE TABLE IF NOT EXISTS users (id int);\n"
            "CREATE UNIQUE INDEX idx_users ON users(id);\n"
            "create or replace view v_users as select 1;\n"
            "INSERT INTO users VALUES (1);\nDROP TABLE old;\n"
        )
        info = bi.analyze("schema.sql", text)
        facts = dict(info["facts"])
        self.assertEqual(facts["Tables"], "1")
        self.assertEqual(facts["Indexes"], "1")
        self.assertEqual(facts["Views"], "1")
        self.assertEqual(facts["Destructive"], "1")
        self.assertEqual([(n, l) for _b, n, _r, _lv, l in info["outline"]][:2],
                         [("users", 4), ("idx_users", 5)])

    def test_desktop_entry_fields_name_the_command_without_probing_the_disk(self):
        text = (
            "[Desktop Entry]\nType=Application\nName=Viewer\n"
            "Exec=/nonexistent/viewer %f\nTerminal=true\nCategories=Utility;Graphics;\n"
            "[Desktop Action new]\nName=New\n"
        )
        with patch.object(bi, "which", side_effect=AssertionError("PATH lookup")), \
                patch.object(bi.os, "access", side_effect=AssertionError("file probe")):
            info = bi.analyze("viewer.desktop", text)
        facts = dict(info["facts"])
        self.assertEqual(facts["Name"], "Viewer")
        self.assertEqual(facts["Command"], "/nonexistent/viewer")
        self.assertNotIn("Executable", facts)
        self.assertEqual(facts["Terminal"], "Yes")
        self.assertEqual([(n, l) for _b, n, _r, _lv, l in info["outline"]],
                         [("Desktop Entry", 1), ("Desktop Action new", 7)])

    def test_bare_desktop_and_service_commands_are_not_looked_up_on_the_path(self):
        with patch.object(bi, "which", side_effect=AssertionError("PATH lookup")), \
                patch.object(bi.os, "access", side_effect=AssertionError("file probe")):
            desktop = dict(bi.analyze("a.desktop", "[Desktop Entry]\nName=A\nExec=sh -c x\n")["facts"])
            unit = dict(bi.analyze("a.service", "[Service]\nExecStart=/bin/sh -c x\n")["facts"])
        self.assertEqual(desktop["Command"], "sh")
        self.assertEqual(unit["Command"], "/bin/sh")
        self.assertNotIn("Executable", desktop)
        self.assertNotIn("Executable", unit)

    def test_service_unit_fields(self):
        text = (
            "[Unit]\nDescription=Demo\nAfter=network.target\n[Service]\n"
            "Type=simple\nExecStart=-/usr/bin/demo --flag\nRestart=on-failure\n"
            "User=demo\n[Install]\nWantedBy=multi-user.target\n"
        )
        facts = dict(bi.analyze("demo.service", text)["facts"])
        self.assertEqual(facts["Description"], "Demo")
        self.assertEqual(facts["Command"], "/usr/bin/demo")
        self.assertEqual(facts["Restart"], "on-failure")
        self.assertEqual(facts["Wanted By"], "multi-user.target")

    def test_make_rules_split_on_the_first_colon(self):
        text = "a b: dep\nlib::\n\ttrue\nx := 1\ny = a:b\nfoo: CFLAGS=-O2\n"
        info = bi.analyze("Makefile", text)
        self.assertEqual([t for t, _ in info["targets"]], ["a", "b", "lib"])
        self.assertEqual(dict(info["facts"])["Targets"], "3")

    def test_make_parsing_stays_fast_on_a_long_line_without_a_colon(self):
        started = time.perf_counter()
        info = bi.analyze("Makefile", "a" + " " * 30_000 + "b\n")
        self.assertLess(time.perf_counter() - started, 1.0)
        self.assertEqual(info["targets"], [])

    def test_sql_comment_markers_inside_strings_do_not_hide_statements(self):
        text = (
            "INSERT INTO notes VALUES ('a -- b; DROP TABLE x');\n"
            "SELECT ';;;', '/* not a comment';\n"
            "INSERT INTO notes VALUES ('multi\nDROP TABLE y;\nline');\n"
            "CREATE TABLE real_one (id int); -- trailing\n"
        )
        info = bi.analyze("s.sql", text)
        facts = dict(info["facts"])
        self.assertEqual(facts["Tables"], "1")
        self.assertNotIn("Destructive", facts)
        self.assertEqual(facts["Statements"], "4")
        self.assertEqual([(n, l) for _b, n, _r, _lv, l in info["outline"]], [("real_one", 6)])

    def test_sql_quoted_identifiers_survive_comment_stripping(self):
        info = bi.analyze("s.sql", 'CREATE TABLE "odd--name" (id int);\n')
        self.assertEqual([n for _b, n, _r, _lv, _l in info["outline"]], ["odd--name"])

    def test_sql_comment_stripping_stays_fast_on_unterminated_input(self):
        for text in ("/*" * 20_000, "'" * 40_001, '"' * 40_001, "-- x\n" * 20_000):
            started = time.perf_counter()
            bi.analyze("s.sql", text)
            self.assertLess(time.perf_counter() - started, 1.0, text[:3])

    def test_dockerfile_dedupes_in_order_and_stays_fast_with_many_values(self):
        info = bi.analyze("Dockerfile", "FROM a\nFROM b\nFROM a\nEXPOSE 80 443 80\n")
        facts = dict(info["facts"])
        self.assertEqual(facts["Base Images"], "a, b")
        self.assertEqual(facts["Exposed Ports"], "80, 443")
        text = "FROM scratch\nEXPOSE " + " ".join(str(n) for n in range(1, 60_000)) + "\n"
        started = time.perf_counter()
        facts = dict(bi.analyze("Dockerfile", text)["facts"])
        self.assertLess(time.perf_counter() - started, 1.0)
        self.assertLessEqual(len(facts["Exposed Ports"]), bi.MAX_FIELD)

    def test_dockerfile_start_command_never_shows_arguments(self):
        for line, shown in (
            ('CMD ["app", "--token=hunter2"]', "Cmd: app"),
            ("CMD app --password hunter2", "Cmd: app"),
            ("CMD DB_PASSWORD=hunter2 app --key hunter2", "Cmd: app"),
            ('CMD DB_PASSWORD="private hunter2" app', "Cmd: app"),
            ('ENTRYPOINT ["/bin/run", "hunter2"]', "Entrypoint: /bin/run"),
        ):
            facts = dict(bi.analyze("Dockerfile", f"FROM alpine:3\n{line}\n")["facts"])
            self.assertEqual(facts["Starts With"], shown, line)
            self.assertNotIn("hunter2", " ".join(str(v) for v in facts.values()), line)

    def test_invalid_command_does_not_leak_a_partial_value_or_break_preview(self):
        for line in ('CMD DB_PASSWORD="private hunter2', "CMD [not json hunter2", "CMD " + "[" * 3000):
            facts = dict(bi.analyze("Dockerfile", "FROM alpine\n" + line)["facts"])
            self.assertNotIn("Starts With", facts)

    def test_huge_fields_are_clipped(self):
        big = "x" * 200_000
        cases = {
            "Makefile": f"{big} = 1\n{big}:\n\ttrue\n",
            "Dockerfile": f"FROM {big}\nEXPOSE {big}\nUSER {big}\n",
            "s.sql": f"CREATE TABLE {big} (id int);\n",
            "a.desktop": f"[{big}]\nName={big}\nExec={big}\n",
        }
        for name, text in cases.items():
            info = bi.analyze(name, text)
            for key, value in info["facts"]:
                self.assertLessEqual(len(str(value)), bi.MAX_FIELD, f"{name} {key}")
            for _badge, shown, right, _level, _line in info["outline"]:
                self.assertLessEqual(len(shown), bi.MAX_FIELD, name)

    def test_analysis_is_bounded(self):
        text = "".join(f"t{i}:\n\ttrue\n" for i in range(5000))
        info = bi.analyze("Makefile", text)
        self.assertLessEqual(len(info["outline"]), bi.MAX_ROWS)
        self.assertLessEqual(len(info["targets"]), bi.MAX_TARGETS)
        long_lines = "x\n" * (bi.MAX_LINES + 50)
        self.assertTrue(bi.analyze("Dockerfile", long_lines)["truncated"])


class Recorder:
    """Stands in for the inspector so calls can be asserted directly."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        return lambda *a, **k: self.calls.append((name, a, k))


class Attach(unittest.TestCase):
    def test_outline_reports_the_declaration_kind(self):
        for path, text, name, kind in (
            ("lib.rs", "pub struct Client;", "Client", "Struct"),
            ("app.js", "export class Network {}", "Network", "Class"),
            (".zshrc", "alias ll='ls -al'", "ll", "Alias"),
            ("settings.ini", "[editor]\nsize=12", "size", "Key"),
        ):
            with self.subTest(path=path):
                shell, _ = self.shell(path, text)
                self.assertEqual(self.rows(shell)[name].accessibleDescription().split()[0], kind)

    def test_incomplete_export_lists_are_not_offered_for_copy(self):
        text = "".join(f"export A{i}=1\n" for i in range(bi.MAX_ROWS+1))
        calls, _ = self.recorded(".zprofile", text)
        self.assertNotIn("file_actions", [method for method, _, _ in calls])

    def test_real_copy_buttons_keep_their_separate_lists(self):
        shell, _ = self.shell("app.js", "export const API = 1;\nfunction load() {}")
        buttons = {b.text(): b for b in shell.inspector.findChildren(QPushButton)}
        with patch.object(self.w, "_copy_text") as copy:
            buttons["Copy Exports"].click()
            self.assertEqual(copy.call_args.args[0], "API")
            buttons["Copy Functions"].click()
            self.assertEqual(copy.call_args.args[0], "load")

    def test_copy_actions_use_only_declared_names(self):
        for name, text, title, copied in (
            (".zshrc", "export TOKEN=hidden\nexport PATH=hidden\n", "Copy Exports", "TOKEN\nPATH"),
            ("app.js", "export const value = 'hidden';\nconst privateName = 2;", "Copy Exports", "value"),
            ("app.rs", "pub fn fetch() {}\nfn main() {}", "Copy Functions", "fetch\nmain"),
            ("lib.rs", "pub struct Client;\nfn main() {}", "Copy Public Items", "Client"),
        ):
            with self.subTest(name=name):
                calls, _ = self.recorded(name, text)
                actions = {label: fn for method, args, _ in calls if method == "file_actions"
                           for label, fn in args[0]}
                with patch.object(self.w, "_copy_text") as copy:
                    actions[title]()
                    self.assertEqual(copy.call_args.args[0], copied)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        patch.object(q, "SandboxJob", Job).start()
        self.addCleanup(patch.stopall)
        self.w = q.QuickView()
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.dismiss)

    def shell(self, name, text):
        path = self.root / name
        path.write_text(text)
        self.w.show_files([str(path)])
        self.w._render_job.frame(json.dumps({"text": text}).encode())
        app.processEvents()
        return self.w._shell, str(path)

    def rows(self, shell):
        return {b.accessibleName(): b for b in shell.inspector.findChildren(QPushButton, "inspItem")}

    def test_unrecognised_file_is_ignored(self):
        shell, path = self.shell("notes.txt", "hi")
        self.assertIsNone(bi.attach(self.w, shell, path, "hi", Mock()))

    def test_empty_file_reports_no_content(self):
        shell = Mock(inspector=Recorder())
        self.assertEqual(bi.attach(self.w, shell, str(self.root / "Makefile"), "", Mock()), "Makefile")
        names = [c[0] for c in shell.inspector.calls]
        self.assertIn("note", names)
        self.assertNotIn("symbols", names)

    def test_outline_rows_jump_to_their_line(self):
        shell, path = self.shell("Dockerfile", "FROM a AS one\nFROM b\n")
        jump = Mock()
        bi.attach(self.w, shell, path, "FROM a AS one\nFROM b\n", jump)
        app.processEvents()
        self.rows(shell)["one"].click()
        jump.assert_called_once_with(1)

    def test_configuration_section_and_key_jump_to_their_lines(self):
        text = "# note\n[server]\nport=1234\n"
        shell, path = self.shell("app.ini", text)
        jump = Mock()
        bi.attach(self.w, shell, path, text, jump)
        rows = self.rows(shell)
        rows["server"].click()
        jump.assert_called_once_with(2)
        jump.reset_mock()
        rows["port"].click()
        jump.assert_called_once_with(3)

    def recorded(self, name, text, **shell_attrs):
        path = self.root / name
        path.write_text(text)
        self.w.show_files([str(path)])
        shell = SimpleNamespace(inspector=Recorder(), **shell_attrs)
        bi.attach(self.w, shell, str(path), text, Mock())
        return shell.inspector.calls, str(path)

    def sections(self, calls):
        return [(a[0], a[1:], k) for n, a, k in calls if n == "section"]

    def test_outline_section_is_named_for_the_file_kind(self):
        calls, _ = self.recorded("Dockerfile", "FROM a\n")
        titles = [s[0] for s in self.sections(calls)]
        self.assertEqual(titles, ["Dockerfile", "Dockerfile Outline"])

    def test_run_target_section_has_a_compact_count_and_a_hint(self):
        calls, _ = self.recorded("Makefile", "a:\n\ttrue\nb:\n\ttrue\n")
        title, rest, kwargs = self.sections(calls)[-1]
        self.assertEqual(title, "Run Target")
        self.assertEqual(rest, ("2 targets",))
        self.assertIn("confirm", kwargs["hint"])
        calls, _ = self.recorded("Makefile", "a:\n\ttrue\n")
        self.assertEqual(self.sections(calls)[-1][1], ("1 target",))

    def test_run_targets_need_the_staged_identity_when_one_is_present(self):
        _, path = self.recorded("Makefile", "a:\n\ttrue\n")
        staged = _identity(self.w, path)
        self.assertIsNotNone(staged)
        shell = SimpleNamespace(inspector=Recorder(), build_identity=staged)
        bi.attach(self.w, shell, path, "a:\n\ttrue\n", Mock())
        calls = shell.inspector.calls
        self.assertIn("Run Target", [s[0] for s in self.sections(calls)])
        calls, _ = self.recorded("Makefile", "a:\n\ttrue\n", build_identity=(0, 0, 0, 0))
        self.assertNotIn("Run Target", [s[0] for s in self.sections(calls)])
        self.assertNotIn("items", [c[0] for c in calls])
        calls, _ = self.recorded("Makefile", "a:\n\ttrue\n", build_identity=None)
        self.assertIn("Run Target", [s[0] for s in self.sections(calls)])

    def run_target(self, argv_terminal=("xdg-terminal-exec", "--hold", "--"), answer="Yes"):
        shell, path = self.shell("Makefile", "all:\n\t@echo hi\n")
        text = "all:\n\t@echo hi\n"
        bi.attach(self.w, shell, path, text, Mock())
        app.processEvents()
        launch = Mock()
        self.w._launch = launch
        ask = Mock(return_value=answer)
        with patch("qv.preview.build_inspector._terminal", return_value=list(argv_terminal)), \
                patch("qv.preview.build_inspector.which", return_value="/usr/bin/make"), \
                patch.object(AlertDialog, "ask", ask):
            self.rows(shell)["Run all"].click()
        return launch, ask, path

    def test_run_target_confirms_exact_command_then_launches_without_shell(self):
        launch, ask, path = self.run_target()
        expected = ["xdg-terminal-exec", "--hold", "--", "/usr/bin/make", "-C", str(self.root),
                    "-f", "Makefile", "--", "all"]
        launch.assert_called_once_with(expected, path, dismiss=False)
        message = ask.call_args.args[2]
        self.assertIn(shlex.join(["make", "-C", str(self.root), "-f", "Makefile", "--", "all"]), message)
        self.assertIn(str(self.root), message)
        self.assertIn(("No", "outline", True), ask.call_args.kwargs["choices"])

    def test_declined_confirmation_never_launches(self):
        launch, _ask, _path = self.run_target(answer="No")
        launch.assert_not_called()

    def test_changed_file_blocks_the_run(self):
        shell, path = self.shell("Makefile", "all:\n\t@echo hi\n")
        bi.attach(self.w, shell, path, "all:\n\t@echo hi\n", Mock())
        app.processEvents()
        launch = Mock()
        self.w._launch = launch
        (self.root / "Makefile").write_text("all:\n\t@rm -rf nothing\n")
        with patch("qv.preview.build_inspector._terminal", return_value=["t", "--"]), \
                patch("qv.preview.build_inspector.which", return_value="/usr/bin/make"), \
                patch.object(AlertDialog, "ask", return_value="Yes"):
            self.rows(shell)["Run all"].click()
        launch.assert_not_called()

    def test_no_terminal_means_no_launch(self):
        launch, _ask, _path = self.run_target(argv_terminal=())
        launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
