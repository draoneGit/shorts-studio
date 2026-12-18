import json

from douyin_collector.parse import is_search_api, videos_from_response
import datetime as dt

from douyin_collector.scoring import (Rules, hard_filter, ingredient_points, judge, kid_taste_points,
                                      percentiles, popularity_points, rank, simplicity_points)
from douyin_collector import store


def aweme(aid, desc="宝宝早餐 简单 鸡蛋饼", likes=50000, collect=8000, dur_ms=45000, w=1080, h=1920, **extra):
    d = {
        "aweme_id": aid,
        "desc": desc,
        "create_time": 1765843200,
        "author": {"nickname": "妈妈厨房", "uid": "1", "sec_uid": "MS4w"},
        "statistics": {"digg_count": likes, "comment_count": 300, "collect_count": collect,
                       "share_count": 900, "play_count": 0},
        "video": {"duration": dur_ms, "width": w, "height": h,
                  "cover": {"url_list": ["https://p3.example/cover.jpg"]}},
        "text_extra": [{"hashtag_name": "儿童早餐"}],
    }
    d.update(extra)
    return d


# '종합' 탭 응답 형태: data[].aweme_info, 합집 카드 안의 영상, 사진 묶음 포함
GENERAL = {
    "status_code": 0,
    "data": [
        {"type": 1, "aweme_info": aweme("111")},
        {"type": 1, "aweme_info": aweme("111")},  # 중복
        {"type": 996, "aweme_mix_info": {"mix_items": [aweme("222", dur_ms=200000)]}},
        {"type": 1, "aweme_info": aweme("333", images=[{"url": "x"}])},  # 사진 묶음
    ],
    "has_more": 1,
}


def test_is_search_api():
    assert is_search_api("https://www.douyin.com/aweme/v1/web/search/item/?keyword=a")
    assert is_search_api("https://www.douyin.com/aweme/v1/web/general/search/single/?x=1")
    assert not is_search_api("https://www.douyin.com/aweme/v1/web/comment/list/")


def test_parse_general_response():
    vids = videos_from_response(GENERAL, "宝宝早餐")
    assert [v.aweme_id for v in vids] == ["111", "222"]
    v = vids[0]
    assert v.url == "https://www.douyin.com/video/111"
    assert v.duration_s == 45.0
    assert v.digg_count == 50000 and v.collect_count == 8000
    assert v.hashtags == ["儿童早餐"]
    assert v.is_vertical
    assert v.keyword == "宝宝早餐"
    assert v.create_time.startswith("2025-12-16")


def test_duration_in_seconds_is_kept():
    v = videos_from_response({"data": [aweme("9", dur_ms=40)]})[0]
    assert v.duration_s == 40.0


NOW = dt.datetime(2026, 12, 16, tzinfo=dt.timezone.utc)


def one(**kw):
    return videos_from_response({"data": [aweme("x", **kw)]})[0]


def test_hard_filters():
    r = Rules()
    assert hard_filter(one(), r) == []
    assert hard_filter(one(dur_ms=95000), r) == []      # 3분 미만은 통과
    assert hard_filter(one(dur_ms=180000), r)           # 3분은 제외
    assert hard_filter(one(dur_ms=39000), r)            # 40초 미만 제외
    assert hard_filter(one(likes=499), r)               # 좋아요 500 미만 제외
    assert hard_filter(one(likes=500), r) == []
    assert hard_filter(one(w=1920, h=1080), r)
    assert hard_filter(one(w=540, h=960), r)          # 720p 미만
    assert hard_filter(one(desc="小米辣炒蛋"), r)
    assert hard_filter(one(desc="宝宝早餐 不辣 鸡蛋"), r) == []   # '안 맵다'는 통과
    assert hard_filter(one(desc="早餐 加点料酒"), r)
    assert hard_filter(one(desc="早餐 购物车同款"), r)
    j = judge(one(dur_ms=200000), r)
    assert not j.passed and j.score == 0


def test_item_points():
    r = Rules()
    assert ingredient_points("鸡蛋 吐司 牛奶", r)[0] == 20
    assert ingredient_points("鸡蛋", r)[0] == 10
    assert ingredient_points("油条 鸡蛋 牛奶", r)[0] == 0
    assert kid_taste_points("芝士吐司", r)[0] == 15
    assert kid_taste_points("孜然 吐司", r)[0] == 0
    assert simplicity_points("5分钟搞定")[0] == 15
    assert simplicity_points("40分钟")[0] == 0
    assert simplicity_points("烤箱 5分钟")[0] == 0
    assert simplicity_points("简单")[0] == 7.5


def test_popularity_levels_and_adjustments():
    r = Rules()
    v = one(likes=10000, collect=100)                  # 저장 비율 낮음
    assert popularity_points(v, 0.95, r, NOW)[0] == 20
    assert popularity_points(v, 0.6, r, NOW)[0] == 10
    assert popularity_points(v, 0.3, r, NOW)[0] == 0
    saved = one(likes=10000, collect=5000)             # 저장 비율 0.5 → 한 단계 위
    assert popularity_points(saved, 0.6, r, NOW)[0] == 20
    old = dict(aweme("o", likes=10000, collect=100), create_time=1600000000)  # 2020년
    oldv = videos_from_response({"data": [old]})[0]
    assert popularity_points(oldv, 0.95, r, NOW)[0] == 10


def test_full_score_and_manual_override():
    r = Rules()
    v = one(desc="5分钟 芝士吐司 鸡蛋 牛奶")
    j = judge(v, r, pct=0.95, now=NOW)
    # 재료20 + 인기20 + 입맛15 + 간단15 + 비주얼10(가정) + 편집5(가정)
    assert j.score == 85 and j.passed
    j2 = judge(v, r, pct=0.95, manual={"visual": "0", "edit": "0"}, now=NOW)
    assert j2.score == 70 and j2.passed
    j3 = judge(one(desc="早餐"), r, pct=0.3, now=NOW)
    assert not j3.passed


def test_rank_percentile_per_keyword():
    vids = videos_from_response({"data": [aweme(str(i), likes=1000 * (i + 1), collect=0) for i in range(10)]}, "kw")
    pct = percentiles(vids)
    assert pct["9"] == 1.0 and pct["0"] == 0.1
    ranked = rank(vids, Rules(), now=NOW)
    assert ranked[0].video.aweme_id == "9"


def test_rules_from_dict_ignores_unknown():
    r = Rules.from_dict({"max_duration_s": 60, "nope": 1})
    assert r.max_duration_s == 60 and r.top_n == 20 and r.pass_score == 70


def test_store_roundtrip(tmp_path):
    vids = videos_from_response(GENERAL, "kw")
    coll = {}
    assert store.merge(coll, vids) == 2
    assert store.merge(coll, vids) == 0
    p = tmp_path / "c.jsonl"
    store.save_collected(p, coll)
    back = store.load_collected(p)
    assert back["111"].hashtags == ["儿童早餐"]
    m = tmp_path / "manual.csv"
    m.write_text("aweme_id,visual,edit\n111,20,10\n", encoding="utf-8-sig")
    assert store.load_manual_scores(m) == {"111": {"visual": "20", "edit": "10"}}
    out = tmp_path / "cand.csv"
    store.save_candidates(out, rank(list(back.values()), Rules()))
    text = out.read_text(encoding="utf-8-sig")
    assert text.splitlines()[0].startswith("passed,score,재료,인기")
    assert "https://www.douyin.com/video/111" in text


def test_special_line_breaks_in_title_survive_save_and_load(tmp_path):
    v = videos_from_response({"data": [aweme("u1", desc="宝宝早餐 简单 好吃\x85")]})[0]
    assert " " not in v.title and v.title == "宝宝早餐 简单 好吃"
    # 예전 버전이 특수 문자를 그대로 저장한 파일도 읽혀야 한다
    p = tmp_path / "c.jsonl"
    p.write_text(json.dumps({"aweme_id": "old", "url": "u", "title": "a b"}, ensure_ascii=False) + "\n",
                 encoding="utf-8")
    assert store.load_collected(p)["old"].title == "a b"
    coll = {"u1": v}
    store.save_collected(p, coll)
    assert store.load_collected(p)["u1"].title == v.title


def test_dedupe_by_id_and_content_key():
    from douyin_collector.parse import Video
    from douyin_collector.store import content_key, dedupe

    a = Video(aweme_id="1", url="", title="宝宝早餐 鸡蛋饼做法 #早餐", duration_s=45.2, digg_count=100)
    a2 = Video(aweme_id="2", url="", title="宝宝早餐鸡蛋饼做法！ #宝宝辅食", duration_s=44.8, digg_count=900)  # 다시 올린 같은 영상
    b = Video(aweme_id="3", url="", title="南瓜小米粥 简单好喝", duration_s=60, digg_count=50)
    c = Video(aweme_id="4", url="", title="南瓜小米粥简单好喝", duration_s=60.3, digg_count=70)
    d = Video(aweme_id="5", url="", title="早餐", duration_s=60)  # 제목이 짧으면 ID 로만 구분
    assert content_key(a) == content_key(a2) and content_key(d) == "id:5"
    kept, n_done, n_dup = dedupe([a, a2, b, c, d], done_ids={"3"})
    assert [v.aweme_id for v in kept] == ["2", "5"] and n_done == 1 and n_dup == 2
