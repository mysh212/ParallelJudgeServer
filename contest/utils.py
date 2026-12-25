from utils.cache import cache
from utils.constants import CacheKey
from utils.shortcuts import rand_str


def get_cached_rank(contest_id, get_rank):
    # The version is read before the rank. If a result arrives in the meantime, the old rank is not used again.
    version = cache.get(f"{CacheKey.contest_rank_version}:{contest_id}")
    key = f"{CacheKey.contest_rank_cache}:{contest_id}"
    cached = cache.get(key)
    if cached and cached[0] == version:
        return cached[1]
    rank = get_rank()
    if rank:
        cache.set(key, (version, rank))
    return rank


def clear_contest_rank(contest_id):
    cache.set(f"{CacheKey.contest_rank_version}:{contest_id}", rand_str(8))
