"""Public account details only. Authentication stays in the isolated browser."""
import shutil
from pathlib import Path
from urllib.parse import urlsplit
from modules.paths import data_dir


def read(client):
    try:
        host = urlsplit(client.driver.current_url).hostname or ''
        if not (host.endswith('.youtube.com') or host.endswith('.tiktok.com')):
            return {}
        result = client.driver.execute_script(r"""
            const find = selectors => document.querySelector(selectors);
            const user = find('ytcp-navigation-drawer #entity-name, #channel-name #text, [data-e2e="profile-username"], [data-e2e="user-title"]');
            const link = find('a[data-e2e="profile-icon"], a[data-e2e="nav-profile"]');
            const image = find('ytcp-navigation-drawer img#img, #avatar-btn img, [data-e2e="profile-icon"] img, [data-e2e="nav-profile"] img, [class*="Avatar"] img');
            return {name: link?.pathname?.match(/^\\/(@[^/]+)/)?.[1] || user?.textContent || image?.alt || '',
                    avatar: image?.currentSrc || ''};
        """)
        avatar = result['avatar']
        url = urlsplit(avatar)
        if url.scheme != 'https' or not (url.hostname or '').endswith(('.ggpht.com','.googleusercontent.com','.ytimg.com','.tiktokcdn.com','.tiktokcdn-us.com','.tiktokcdn-eu.com','.tiktok.com')):
            avatar = ''
        return dict(name=result['name'].strip()[:80],avatar=avatar[:2048])
    except Exception:
        return {}


def sign_out(client, slot):
    if client.PROFILE not in ('youtube','tiktok') or slot not in ('default','2','3','4','5'):
        raise ValueError('Invalid service or slot.')
    client.close()
    root = Path(data_dir()).resolve()/'browser_profiles'
    target = root/(client.PROFILE + ('' if slot=='default' else '-'+slot))
    if root.resolve()!=root or target.resolve()!=target:
        raise OSError('Linked browser profile')
    if target.exists():
        shutil.rmtree(target)
