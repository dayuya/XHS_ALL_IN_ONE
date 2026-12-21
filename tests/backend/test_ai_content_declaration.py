import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from backend.app.api.drafts import DraftSendToPublishRequest
from backend.app.api.platforms.xhs.creator import CreatorImagePublishRequest, CreatorVideoPublishRequest
from backend.app.api.publish import PublishJobUpdateRequest, _update_publish_options
from xhs_utils.xhs_creator_util import get_post_note_image_data, get_post_note_video_data


@pytest.mark.parametrize("media_type", ["image", "video"])
@pytest.mark.parametrize("post_time", [None, 1797865800000])
def test_content_declaration_preserves_other_publish_fields(media_type, post_time):
    asset = {"fileIds": "fixture-asset", "width": 1080, "height": 1440}
    args = ("title", "body", post_time, {}, 0)
    if media_type == "image":
        builder, args = get_post_note_image_data, args + ([asset],)
    else:
        builder, args = get_post_note_video_data, args + (asset, asset)

    default = builder(*args)
    explicitly_not_ai = builder(*args, ai_generated=False)
    declared = builder(*args, ai_generated=True)
    assert default == explicitly_not_ai

    old_binds = json.loads(default["common"]["business_binds"])
    new_binds = json.loads(declared["common"]["business_binds"])
    assert "userDeclarationBind" not in old_binds
    assert new_binds.pop("userDeclarationBind") == {"origin": 2}
    assert new_binds == old_binds

    declared["common"]["business_binds"] = default["common"]["business_binds"]
    assert declared == default


@pytest.mark.parametrize("request_type, args", [
    (DraftSendToPublishRequest, {}),
    (PublishJobUpdateRequest, {}),
    (CreatorImagePublishRequest, {"account_id": 1, "title": "title", "image_file_infos": [{}]}),
    (CreatorVideoPublishRequest, {"account_id": 1, "title": "title"}),
])
def test_declaration_requires_actual_boolean(request_type, args):
    assert request_type(**args).ai_generated is None
    assert request_type(**args, ai_generated=True).ai_generated is True
    assert request_type(**args, ai_generated=False).ai_generated is False
    with pytest.raises(ValidationError):
        request_type(**args, ai_generated="false")


def test_modify_pending_declaration_preserves_other_options():
    job = SimpleNamespace(publish_options='{"topics":["设计"],"ai_generated":true}')
    _update_publish_options(job, PublishJobUpdateRequest(location="上海"))
    assert json.loads(job.publish_options) == {
        "topics": ["设计"], "ai_generated": True, "location": "上海",
    }
    _update_publish_options(job, PublishJobUpdateRequest(ai_generated=False))
    assert json.loads(job.publish_options)["ai_generated"] is False
    _update_publish_options(job, PublishJobUpdateRequest(ai_generated=None))
    assert json.loads(job.publish_options) == {"topics": ["设计"], "location": "上海"}


def test_creator_adapter_sends_declaration_in_serialized_request(monkeypatch):
    from apis import xhs_creator_apis
    from backend.app.adapters.xhs.creator_api_adapter import XhsCreatorApiAdapter
    from xhs_utils import xhs_creator_util
    from xhs_utils.xhs_creator import XHSCreatorAuth
    from xhs_utils.xhs_pc import params

    def request_params(path, data, method, **kwargs):
        assert method == "POST"
        return {}, {}, json.dumps(data, ensure_ascii=False)

    captured = []

    def post(url, **kwargs):
        captured.append(json.loads(kwargs["data"]))
        return SimpleNamespace(json=lambda: {"success": True})

    fake_api = SimpleNamespace(
        base_url="https://example.test", edith_url="https://example.test",
        _request_params=request_params, http=SimpleNamespace(post=post),
    )
    monkeypatch.setattr(XHSCreatorAuth, "from_cookie", lambda _: object())
    monkeypatch.setattr(xhs_creator_apis, "XHS_Creator_Apis", lambda _: fake_api)
    monkeypatch.setattr(xhs_creator_util, "load_creator_rap_fingerprint_hex", lambda: "")
    monkeypatch.setattr(params, "generate_x_rap_param", lambda *args, **kwargs: "fixture")

    result = XhsCreatorApiAdapter("fixture").post_note({
        "title": "title", "desc": "body", "type": 0, "media_type": "image",
        "image_file_infos": [{"fileIds": "fixture", "width": 1080, "height": 1440}],
        "ai_generated": True,
    })
    assert result["success"] is True
    assert len(captured) == 1
    assert json.loads(captured[0]["common"]["business_binds"])["userDeclarationBind"] == {"origin": 2}
