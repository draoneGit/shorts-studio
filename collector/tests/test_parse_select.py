import json

from douyin_collector.parse import is_search_api, videos_from_response
from douyin_collector.scoring import Rules, judge, rank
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


def test_judge_filters():
    r = Rules()
    good, long_ = videos_from_response(GENERAL)
    assert judge(good, r).passed
    j = judge(long_, r)
    assert not j.passed and any("길이" in x for x in j.reasons)

    spicy = videos_from_response({"data": [aweme("4", desc="麻辣早餐")]})[0]
    assert not judge(spicy, r).passed
    wide = videos_from_response({"data": [aweme("5", w=1920, h=1080)]})[0]
    assert not judge(wide, r).passed
    few = videos_from_response({"data": [aweme("6", likes=10, collect=0)]})[0]
    assert not judge(few, r).passed


def test_rank_orders_passed_first_by_score():
    vids = videos_from_response({"data": [
        aweme("a", likes=2000, collect=10),
        aweme("b", likes=900000, collect=100000),
        aweme("c", desc="麻辣", likes=5000000),
    ]})
    ids = [j.video.aweme_id for j in rank(vids, Rules())]
    assert ids == ["b", "a", "c"]


def test_rules_from_dict_ignores_unknown():
    r = Rules.from_dict({"max_duration_s": 60, "nope": 1})
    assert r.max_duration_s == 60


def test_store_roundtrip(tmp_path):
    vids = videos_from_response(GENERAL, "kw")
    coll = {}
    assert store.merge(coll, vids) == 2
    assert store.merge(coll, vids) == 0
    p = tmp_path / "c.jsonl"
    store.save_collected(p, coll)
    back = store.load_collected(p)
    assert back["111"].hashtags == ["儿童早餐"]
    out = tmp_path / "cand.csv"
    store.save_candidates(out, rank(list(back.values()), Rules()))
    text = out.read_text(encoding="utf-8-sig")
    assert text.splitlines()[0].startswith("passed,score,url,category")
    assert "https://www.douyin.com/video/111" in text
