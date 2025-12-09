// Dark mode initializer and main feed client logic
(function(){
    // Single-instance dark mode initializer
    var darkModeBtn = document.getElementById('dark-mode-toggle');
    if (darkModeBtn) {
        darkModeBtn.onclick = function() {
            document.body.classList.toggle('dark-mode');
            if (document.body.classList.contains('dark-mode')) {
                localStorage.setItem('theme', 'dark');
                this.textContent = '☀️ Light Mode';
            } else {
                localStorage.setItem('theme', 'light');
                this.textContent = '🌙 Dark Mode';
            }
        };
        if (localStorage.getItem('theme') === 'dark') {
            document.body.classList.add('dark-mode');
            darkModeBtn.textContent = '☀️ Light Mode';
        }
    }

    // Feed loader / infinite scroll and render logic
    document.addEventListener('DOMContentLoaded', function() {
        const sortFeed = document.getElementById('sort-feed');
        const postsContainer = document.getElementById('posts-container');

        let feedOffset = 0;
        const FEED_LIMIT = 10;
        // assign to global feedSort declared elsewhere so other scripts can reference it
        window.feedSort = sortFeed ? sortFeed.value : (window.feedSort || 'newest');
        let feedLoading = false;
        let feedHasMore = true;

        function renderPosts(posts, append = false) {
            const html = posts.map(post => {
                const reactions = post.reactions || { 'like': 0, 'love': 0, 'laugh': 0, 'wow': 0, 'sad': 0 };
                let mediaHtml = '';
                if (post.media_url) {
                    let mediaUrl = '';
                    if (typeof post.media_url === 'string' && post.media_url.startsWith('/static')) {
                        mediaUrl = post.media_url;
                    } else {
                        const sub = (post.post_type === 'reel') ? 'reels' : 'images';
                        mediaUrl = `/static/uploads/${sub}/${post.media_url}`;
                    }
                    if (/\.(mp4|mov|avi|webm)$/i.test(mediaUrl)) {
                        if (post.post_type === 'reel') {
                            mediaHtml = `<video class="post-media" playsinline muted loop preload="metadata"><source src="${mediaUrl}" type="video/mp4"></video>`;
                        } else {
                            mediaHtml = `<video controls class="post-media"><source src="${mediaUrl}" type="video/mp4"></video>`;
                        }
                    } else {
                        mediaHtml = `<img src="${mediaUrl}" class="post-media">`;
                    }
                }
                return `\n            <div class="post new-post-animate" id="post-${post.id}">\n                <div class="post-header">\n                    <a href="/profile/${post.author_username}" class="user-profile-link">\n                        <div class="post-user">${post.author_username[0].toUpperCase()}</div>\n                        <div class="post-user-info">\n                            <h3>${post.author_username}</h3>\n                            <span>${post.created_at}</span>\n                        </div>\n                    </a>\n                </div>\n                <div class="post-content">\n                    <p>${post.content}</p>\n                    ${post.mood ? `<div class=\"post-mood mood-${post.mood}\">${post.mood}</div>` : ''}\n                    ${mediaHtml}\n                </div>\n                                <div class=\"post-footer\">\n                                    <div class=\"post-action like-btn\" data-post-id=\"${post.id}\"><i class=\"fas fa-heart\"></i> <span class=\"like-text\">Like</span> <span class=\"like-count\">${post.likes}</span></div>\n                                    <div class=\"post-action comment-btn\" data-post-id=\"${post.id}\"><i class=\"fas fa-comment\"></i> Comment <span class=\"comment-count\">${post.comments}</span></div>\n                                    <div class=\"post-action share-btn\" data-post-id=\"${post.id}\"><i class=\"fas fa-share\"></i> Share <span class=\"share-count\">${post.shares}</span></div>\n                                </div>\n            </div>\n            `;
            }).join('');

            if (append) {
                const temp = document.createElement('div');
                temp.innerHTML = html;
                Array.from(temp.children).forEach(el => {
                    postsContainer.appendChild(el);
                    setTimeout(() => el.classList.remove('new-post-animate'), 700);
                });
                try { window.initDynamicPostControls && window.initDynamicPostControls(); } catch (e) { console.debug('initDynamicPostControls error', e); }
            } else {
                postsContainer.innerHTML = html;
                postsContainer.querySelectorAll('.new-post-animate').forEach(el => {
                    setTimeout(() => el.classList.remove('new-post-animate'), 700);
                });
                try { window.initDynamicPostControls && window.initDynamicPostControls(); } catch (e) { console.debug('initDynamicPostControls error', e); }
            }
        }

        function loadFeedPosts({reset=false} = {}) {
            if (feedLoading || !feedHasMore) return;
            feedLoading = true;
            if (reset) {
                feedOffset = 0;
                feedHasMore = true;
                postsContainer.innerHTML = '';
            }
            fetch(`/api/feed?sort=${feedSort}&offset=${feedOffset}&limit=${FEED_LIMIT}`)
                .then(res => res.json())
                .then(data => {
                    if (data.posts && data.posts.length) {
                        renderPosts(data.posts, !reset && feedOffset > 0);
                        feedOffset += data.posts.length;
                        feedHasMore = data.has_more;
                    } else {
                        feedHasMore = false;
                    }
                })
                .finally(() => { feedLoading = false; });
        }

        window.loadFeedPosts = loadFeedPosts;

        loadFeedPosts();

        if (sortFeed) {
            sortFeed.addEventListener('change', function() {
                feedSort = this.value;
                loadFeedPosts({reset:true});
            });
        }

        window.addEventListener('scroll', function() {
            if (!feedHasMore || feedLoading) return;
            const scrollY = window.scrollY || window.pageYOffset;
            const windowH = window.innerHeight;
            const docH = document.documentElement.scrollHeight;
            if (scrollY + windowH > docH - 300) {
                loadFeedPosts();
            }
        });
    });
})();
