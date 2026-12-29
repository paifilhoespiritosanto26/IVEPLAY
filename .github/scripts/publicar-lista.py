import hashlib, json, os, subprocess, tempfile
from pathlib import Path
repo = os.environ["GITHUB_REPOSITORY"]
assert repo.lower() == "paifilhoespiritosanto26/iveplay"
tag = "iveplay-android"
release_id = 500218333
assets = json.loads("[{\"name\":\"IVEPLAY-Original.apk\",\"id\":955512972,\"old\":\"70a0759f6c2415936438be932b659d03b91f358a30a35e8c93199c2bbd47b96f\",\"version\":\"1.0.9\",\"new\":\"4939158d52333082b53e40e9c5c79ced827601868583f599c117d98b54c0351b\",\"idx\":0,\"previous\":\"1.0.8\"},{\"name\":\"IVEPLAY-Premium.apk\",\"id\":955512988,\"old\":\"9233a70954e25152dbdfab3b358c37ab20a93cc45409a53b2420739105437a3b\",\"version\":\"1.0.9\",\"new\":\"eec413e3b3398b7be1cc8a94816b9d721dde4c30f0c91c8927c9af282967ee95\",\"idx\":1,\"previous\":\"1.0.8\"},{\"name\":\"IVEPLAY-PRO.apk\",\"id\":955512977,\"old\":\"bd41c7d2deea2e57f1a4590caaba17313efd158f85725b338c84b8a71395f9f4\",\"version\":\"1.0.11\",\"new\":\"3d485a7553c375e2a1954fea62ae63038b47145cd2c7fc335ef7d259f769cabf\",\"idx\":2,\"previous\":\"1.0.10\"},{\"name\":\"IVEPLAY-Ultra-HD.apk\",\"id\":955512968,\"old\":\"b0722b8abac91a8965cf671b46e75e953006d418c88026531316220279eec86d\",\"version\":\"1.0.9\",\"new\":\"c10a2f80151ec8fd7c3f349654fccb10c9c65380486855bb0c4313eed5f04b87\",\"idx\":3,\"previous\":\"1.0.8\"}]")
original_body = "Escolha a edição que corresponde à sua licença. Se o aplicativo já está instalado, atualize por cima para manter o cadastro do aparelho.\n\n| Aplicativo | Versão | Código Downloader |\n| --- | --- | --- |\n| [IVEPLAY Original](https://github.com/paifilhoespiritosanto26/IVEPLAY/releases/download/iveplay-android/IVEPLAY-Original.apk) | 1.0.8 | 3940584 |\n| [IVEPLAY PRO](https://github.com/paifilhoespiritosanto26/IVEPLAY/releases/download/iveplay-android/IVEPLAY-PRO.apk) | 1.0.10 | 5676979 |\n| [IVEPLAY Premium](https://github.com/paifilhoespiritosanto26/IVEPLAY/releases/download/iveplay-android/IVEPLAY-Premium.apk) | 1.0.8 | 2621231 |\n| [IVEPLAY Ultra HD](https://github.com/paifilhoespiritosanto26/IVEPLAY/releases/download/iveplay-android/IVEPLAY-Ultra-HD.apk) | 1.0.8 | 3520933 |\n\n[Baixe o guia de instalação com os quatro QR Codes (PDF)](https://github.com/paifilhoespiritosanto26/IVEPLAY/releases/download/iveplay-android/IVEPLAY-Instalacao.pdf)\n"
guide = "sha256:b735b2d4b3fd2d4eb3073f79ca8bf215e7ff9ffec19ebbdd844a73502228d380"
def gh(*args):
    return subprocess.check_output(["gh", *args], text=True)
def get():
    rel = json.loads(gh("api", f"repos/{repo}/releases/tags/{tag}"))
    assert rel["id"] == release_id and not rel["draft"]
    return rel
def byname(rel):
    return {a["name"]:a for a in rel["assets"]}
def rename(id, name, label):
    result = json.loads(gh("api", "--method", "PATCH", f"repos/{repo}/releases/assets/{id}", "-f", f"name={name}", "-f", f"label={label}"))
    assert result["id"] == id and result["name"] == name
def digest(a):
    return a["digest"].removeprefix("sha256:")
def hash_file(path):
    return hashlib.file_digest(path.open("rb"), "sha256").hexdigest()
def update_body(body):
    gh("api", "--method", "PATCH", f"repos/{repo}/releases/{release_id}", "-f", f"body={body}")
new_body = original_body
for spec in assets:
    stem = spec["name"][:-4]
    spec["temp"] = stem+"-"+spec["version"]+"-nova.apk"
    spec["archive"] = stem+"-"+spec["previous"]+"-anterior.apk"
    before = f'{spec["name"]}) | {spec["previous"]} |'
    assert new_body.count(before)==1
    new_body = new_body.replace(before, f'{spec["name"]}) | {spec["version"]} |')
new_body += "\nOs arquivos nomeados **anterior** são backups. Para atualizar, use os links da tabela. Não desinstale o aplicativo.\n"
rel=get()
assert rel["body"] == original_body
current=byname(rel)
assert current["IVEPLAY-Instalacao.pdf"]["digest"]==guide
with tempfile.TemporaryDirectory() as tmp:
    for spec in assets:
        name=spec["name"]
        assert current[name]["id"]==spec["id"] and digest(current[name])==spec["old"]
        assert spec["archive"] not in current
        out=Path(tmp)/spec["temp"]
        with out.open("wb") as f:
            for chunk in sorted(Path("admin-platform/catalog_apks").glob(f'pkg{spec["idx"]}-*')):
                f.write(chunk.read_bytes())
        assert hash_file(out)==spec["new"]
        if spec["temp"] not in current:
            gh("release","upload",tag,str(out),"--repo",repo)
        staged=byname(get())[spec["temp"]]
        assert digest(staged)==spec["new"]
        spec["newid"]=staged["id"]
        print("STAGED",name,spec["version"],staged["id"],flush=True)
    # Each staged asset already has the exact approved hash; retain old asset IDs for rollback.
    try:
        for spec in assets:
            rename(spec["id"],spec["archive"],"Backup anterior — não instalar")
            rename(spec["newid"],spec["name"],"")
        after=byname(get())
        for spec in assets:
            assert digest(after[spec["name"]])==spec["new"]
            assert digest(after[spec["archive"]])==spec["old"]
            assert after[spec["name"]]["id"]==spec["newid"]
        assert after["IVEPLAY-Instalacao.pdf"]["digest"]==guide
        update_body(new_body)
        assert get()["body"]==new_body
    except BaseException:
        # Rename only by known asset identity, never delete the approved old binaries.
        for spec in reversed(assets):
            state={a["id"]:a for a in get()["assets"]}
            if state[spec["newid"]]["name"]==spec["name"]:
                rename(spec["newid"],spec["temp"],"")
            if state[spec["id"]]["name"]==spec["archive"]:
                rename(spec["id"],spec["name"],"")
        update_body(original_body)
        raise
    print("Verified four stable release assets and preserved four previous versions",flush=True)

