from __future__ import annotations

from specpilot.code.chunker import CodeChunk, chunk_file, chunk_repo
from specpilot.code.loader import CodeFile, load_repo
from specpilot.code.retriever import ChunkIndex, build_query, select_chunks, tokenize
from specpilot.schemas import Evidence, Status, Verification
from specpilot.verification.aggregate import aggregate_status
from specpilot.verification.grounding import ground_evidence


def test_python_chunks_have_header_and_functions(sample_paths):
    _, code = sample_paths
    files = load_repo(code)
    assert [f.path for f in files] == ["auth_service.py"]
    chunks = chunk_file(files[0])
    symbols = [c.symbol for c in chunks]
    assert symbols[0] == "(header)"          # 상수 MAX_LOGIN_FAILURES 가 여기 있다
    assert "login" in symbols and "change_password" in symbols
    # 조각이 파일을 빈틈없이 덮는다
    covered = sorted((c.start_line, c.end_line) for c in chunks)
    assert covered[0][0] == 1 and covered[-1][1] == files[0].line_count
    for (s1, e1), (s2, e2) in zip(covered, covered[1:]):
        assert s2 == e1 + 1


def test_java_and_mapper_xml_chunking():
    java = CodeFile(path="MemberService.java", language="java", lines="""
package com.x;

import java.util.List;

public class MemberService {
    private static final int MAX_FAIL = 5;

    public LoginResult login(String id, String pw) throws AuthException {
        if (pw == null) {
            throw new AuthException("bad");
        }
        return new LoginResult(true);
    }

    private void lock(Account a) {
        a.setLocked(true);
    }
}
""".strip("\n").splitlines())
    symbols = [c.symbol for c in chunk_file(java)]
    assert symbols == ["(header)", "MemberService", "login", "lock"]

    xml = CodeFile(path="MemberMapper.xml", language="xml", lines="""
<mapper namespace="x">
  <select id="findById" resultType="Member">
    SELECT * FROM member WHERE id = #{id}
  </select>
  <update id="lockAccount">
    UPDATE member SET locked = 1 WHERE id = #{id}
  </update>
</mapper>
""".strip("\n").splitlines())
    assert [c.symbol for c in chunk_file(xml)] == ["(header)", "findById", "lockAccount"]


def test_tokenize_splits_identifiers():
    toks = tokenize("MAX_LOGIN_FAILURES failCount 비밀번호 잠금")
    assert "max_login_failures" in toks and "login" in toks and "failures" in toks
    assert "failcount" in toks and "fail" in toks and "count" in toks
    assert "비밀번호" in toks and "잠금" in toks


def test_retriever_picks_relevant_chunk_and_header(sample_paths):
    _, code = sample_paths
    index = ChunkIndex.build(chunk_repo(load_repo(code)))
    query = build_query(["비밀번호 변경 시 8자 이상인지 검증한다"], ["change_password", "password"])
    chosen = select_chunks(index, query, token_budget=1500)
    symbols = [c.symbol for c in chosen]
    assert "change_password" in symbols
    assert "(header)" in symbols          # 고른 파일의 상수 조각이 따라온다
    assert chosen == sorted(chosen, key=lambda c: (c.file, c.start_line))


def test_retriever_respects_budget(sample_paths):
    _, code = sample_paths
    index = ChunkIndex.build(chunk_repo(load_repo(code)))
    query = build_query(["로그인"], ["login"])
    assert select_chunks(index, query, token_budget=5) == []


def test_grounding_drops_hallucinated_lines_and_downgrades():
    chunks = [CodeChunk(file="a/b.py", start_line=10, end_line=20, symbol="f", text="x\n" * 11)]
    v = Verification(checklist_item_id="REQ-001-C1", status=Status.IMPLEMENTED, confidence="high", reason="r",
                     evidence=[Evidence(file="b.py", start_line=12, end_line=14, note="ok"),
                               Evidence(file="a/b.py", start_line=18, end_line=25, note="spans outside")])
    v, problems = ground_evidence(v, chunks)
    assert [e.file for e in v.evidence] == ["a/b.py"]      # 느슨한 파일명 매칭 후 정규화
    assert len(problems) == 1
    assert v.status == Status.IMPLEMENTED                  # 유효한 근거가 남았으니 유지

    v2 = Verification(checklist_item_id="x", status=Status.MISMATCH, confidence="high", reason="r",
                      evidence=[Evidence(file="a/b.py", start_line=100, end_line=101, note="?")])
    v2, problems2 = ground_evidence(v2, chunks)
    assert v2.status == Status.NEEDS_REVIEW and v2.evidence == [] and problems2


def test_aggregate_rules():
    def v(status):
        return Verification(checklist_item_id="i", status=status, evidence=[], reason="", confidence="high")

    S = Status
    assert aggregate_status([v(S.IMPLEMENTED), v(S.IMPLEMENTED)]) == S.IMPLEMENTED
    assert aggregate_status([v(S.IMPLEMENTED), v(S.MISMATCH)]) == S.MISMATCH
    assert aggregate_status([v(S.NOT_FOUND), v(S.NOT_FOUND)]) == S.NOT_FOUND
    assert aggregate_status([v(S.IMPLEMENTED), v(S.NOT_FOUND)]) == S.PARTIAL
    assert aggregate_status([v(S.IMPLEMENTED), v(S.NEEDS_REVIEW)]) == S.NEEDS_REVIEW
    assert aggregate_status([v(S.IMPLEMENTED), v(S.PARTIAL)]) == S.PARTIAL
    assert aggregate_status([]) == S.NEEDS_REVIEW


def test_annotations_stay_with_their_declaration():
    java = CodeFile(path="LoginController.java", language="java", lines="""
package com.x;

import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/auth")
public class LoginController {

    @PostMapping("/login")
    public LoginResult login(@Valid @RequestBody LoginRequest req) {
        return service.login(req);
    }

    @RequestMapping(
        value = "/logout",
        method = RequestMethod.POST
    )
    @PreAuthorize("isAuthenticated()")
    public void logout() {
        service.logout();
    }
}
""".strip("\n").splitlines())
    chunks = chunk_file(java)
    by_symbol = {c.symbol: c for c in chunks}
    assert by_symbol["(header)"].end_line == 4                       # import 까지만 header
    assert by_symbol["LoginController"].start_line == 5              # @RestController 부터
    assert "@RestController" in by_symbol["LoginController"].text
    assert by_symbol["login"].text.startswith("    @PostMapping")     # 메서드 애노테이션 포함
    assert by_symbol["logout"].text.lstrip().startswith("@RequestMapping(")  # 여러 줄 애노테이션 포함
    assert "@PreAuthorize" in by_symbol["logout"].text
    assert "@PostMapping" not in by_symbol["LoginController"].text   # 앞 조각 꼬리에 남지 않음


def test_python_decorators_stay_with_function():
    py = CodeFile(path="app.py", language="python", lines="""
from flask import Flask
app = Flask(__name__)

@app.route("/login", methods=["POST"])
def login():
    return "ok"
""".strip("\n").splitlines())
    chunks = chunk_file(py)
    login = next(c for c in chunks if c.symbol == "login")
    assert login.text.startswith('@app.route("/login"')
    assert chunks[0].symbol == "(header)" and chunks[0].end_line == 3   # 빈 줄까지 header


def test_config_files_are_loaded(tmp_path):
    (tmp_path / "application.yml").write_text("spring:\n  servlet:\n    multipart:\n      max-file-size: 50MB\n", encoding="utf-8")
    (tmp_path / "Service.java").write_text("public class Service {}\n", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("junk", encoding="utf-8")
    files = load_repo(tmp_path)
    assert [f.path for f in files] == ["Service.java", "application.yml"]
    assert files[1].language == "config"
    index = ChunkIndex.build(chunk_repo(files))
    chosen = select_chunks(index, build_query(["첨부파일은 50MB 이하만 업로드 가능"], ["max-file-size", "multipart"]), 2000)
    assert chosen and chosen[0].file == "application.yml"
