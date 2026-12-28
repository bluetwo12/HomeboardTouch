import json
import unittest
from unittest.mock import patch

from recipe_links import first_url, import_link, linked_urls, platform, youtube_metadata

ID = "AbCdEf01234"
WATCH = "https://www.youtube.com/watch?v=" + ID
RECIPE = '<script type="application/ld+json">'+json.dumps({"@type":"Recipe","name":"Pasta","recipeIngredient":["2 cups pasta"],"recipeInstructions":["Cook."]})+'</script>'


class LinkTests(unittest.TestCase):
    def test_youtube_canonicalization(self):
        for url in [WATCH+"&list=abc", "https://youtu.be/"+ID+"?si=abc",
                    "https://m.youtube.com/shorts/"+ID, "https://www.youtube.com/live/"+ID]:
            self.assertEqual(platform(url),("YouTube",WATCH,ID))
        for url in ["https://youtube.com/playlist?list=x","https://youtu.be/not-a-valid-id",
                    "https://www.instagram.com/someuser/","https://www.tiktok.com/@someone"]:
            with self.assertRaises(ValueError): platform(url)
        self.assertEqual(platform("https://youtube.com.example.org/watch?v="+ID)[0],"")

    def test_other_platforms(self):
        self.assertEqual(platform("https://www.instagram.com/reel/AbCd12/?igsh=x")[:2],
                         ("Instagram","https://www.instagram.com/reel/AbCd12/"))
        self.assertEqual(platform("https://www.tiktok.com/@cook/video/12345?x=y")[:2],
                         ("TikTok","https://www.tiktok.com/@cook/video/12345"))

    def test_facebook_share_links_and_blocked_preview(self):
        for url in ["https://www.facebook.com/share/r/abc123/?mibextid=x","https://fb.watch/abc123/","https://www.facebook.com/watch/?v=1234","https://www.facebook.com/reel/1234"]:
            self.assertEqual(platform(url)[0],"Facebook")
            with patch("recipe_links.fetch_html",side_effect=ValueError("blocked")):
                result=import_link(url)
                self.assertEqual(result["kind"],"social")
                self.assertEqual(result["platform"],"Facebook")
                self.assertIn("Paste",result["warning"])
        with self.assertRaises(ValueError): platform("https://facebook.com/some-profile")
        self.assertEqual(linked_urls("Affiliate tools: https://amzlink.to/123\nPRINT RECIPE: https://food.example/pasta\nhttps://fb.watch/abc/"),["https://food.example/pasta","https://amzlink.to/123"])

    def test_share_text(self):
        self.assertEqual(first_url("", "See this recipe! https://youtu.be/"+ID+" (thanks)"),"https://youtu.be/"+ID)
        self.assertEqual(first_url("javascript:alert(1)"),"")
        self.assertEqual(first_url("https://user:secret@example.com/"),"")

    def test_youtube_api_preview_and_explicit_links(self):
        with patch("recipe_links.youtube_metadata",return_value=("Pasta","2 cups pasta\nhttps://food.example/recipe","Cook")) as api, patch("recipe_links.fetch_html") as fetch:
            result=import_link("https://youtu.be/"+ID,{"youtube_api_key":"secret"})
        api.assert_called_once_with(ID,"secret")
        fetch.assert_not_called()
        self.assertEqual(result["source"],WATCH)
        self.assertEqual(result["links"],["https://food.example/recipe"])
        self.assertNotIn("secret",json.dumps(result))

    def test_youtube_metadata_key_not_disclosed_on_error(self):
        with patch("recipe_links.urllib.request.build_opener", side_effect=OSError("secret-key")):
            with self.assertRaisesRegex(ValueError,"YouTube metadata API") as result:
                youtube_metadata(ID,"secret-key")
            self.assertNotIn("secret-key",str(result.exception))

    def test_social_public_meta_fallback_and_blocked(self):
        html='<meta property="og:title" content="Pasta &amp; sauce"><meta property="og:description" content="Cook pasta. https://food.example/recipe">'
        with patch("recipe_links.fetch_html",return_value=(html,WATCH)):
            result=import_link(WATCH)
        self.assertEqual(result["title"],"Pasta & sauce")
        self.assertEqual(result["links"],["https://food.example/recipe"])
        with patch("recipe_links.fetch_html",side_effect=ValueError("blocked")):
            result=import_link(WATCH)
        self.assertEqual(result["kind"],"social")
        self.assertIn("Paste",result["warning"])
        self.assertEqual(result["description"],"")

    def test_social_structured_recipe_and_ordinary_website(self):
        with patch("recipe_links.fetch_html",return_value=(RECIPE,WATCH)):
            self.assertEqual(import_link(WATCH)["recipe"]["video_source"],WATCH)
        with patch("recipe_links.fetch_html",return_value=(RECIPE,"https://food.example/recipe")):
            self.assertEqual(import_link("https://food.example/recipe")["recipe"]["title"],"Pasta")

    def test_link_candidates_never_auto_fetch(self):
        self.assertEqual(linked_urls("https://food.example/a. https://food.example/a. "+WATCH+" https://user:secret@bad.example/x"),
                         ["https://food.example/a"])
