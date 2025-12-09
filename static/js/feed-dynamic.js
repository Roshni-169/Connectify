// Initializes per-post controls for client-rendered posts (comment/share handlers)
(function(){
    function initForPost(postEl) {
        if (!postEl || postEl.dataset.controlsInitialized) return;
        const postId = (postEl.id && postEl.id.indexOf('post-')===0) ? postEl.id.replace('post-','') : (postEl.getAttribute('data-post-id') || postEl.dataset.postId);
        if (!postId) return;

        // Comment button: toggle a comments section (create if missing)
        const commentBtn = postEl.querySelector('.comment-btn');
        if (commentBtn) {
            commentBtn.addEventListener('click', function(ev){
                try {
                    ev.preventDefault(); ev.stopPropagation();
                    let postElLocal = document.getElementById(`post-${postId}`) || postEl;
                    let commentsSection = document.getElementById(`comments-${postId}`);
                    if (!commentsSection) {
                        commentsSection = document.createElement('div');
                        commentsSection.className = 'comments-section';
                        commentsSection.id = `comments-${postId}`;
                        commentsSection.style.display = 'none';
                        commentsSection.innerHTML = `\n                            <div id="comments-list-${postId}"></div>\n                            <form class="comment-form" data-post-id="${postId}">\n                                <input type="hidden" name="csrf_token" value="${(document.querySelector('input[name="csrf_token"]') || {}).value || ''}"/>\n                                <textarea name="content" placeholder="Write a comment..." required></textarea>\n                                <button type="submit" class="btn btn-primary">Comment</button>\n                            </form>\n                        `;
                        postElLocal.appendChild(commentsSection);
                    }
                    commentsSection.style.display = commentsSection.style.display === 'none' ? '' : 'none';
                    const ta = commentsSection.querySelector('textarea'); if (ta) ta.focus();
                } catch (err) { console.error('initForPost comment handler error', err); }
            });
        }
        // Share button - prefer the floating #share-box if present, otherwise call global openShareModal
        const shareBtn = postEl.querySelector('.share-btn');
        if (shareBtn) {
            shareBtn.addEventListener('click', function(ev){
                try {
                    ev.preventDefault(); ev.stopPropagation();
                    // If a floating share box element exists on the page, prefer that UI (avoid opening modal)
                    if (document.getElementById('share-box')) {
                        // If the page exposes a helper to open the floating box, use it
                        if (typeof window.openShareBox === 'function') {
                            window.openShareBox(postId, this);
                        } else {
                            // Otherwise, do nothing here — another click listener will handle opening the floating box
                            console.debug('Floating share-box present; deferring to page-level handler');
                        }
                        return;
                    }

                    if (typeof window.openShareModal === 'function') {
                        window.openShareModal(postId);
                    } else {
                        console.debug('initForPost: openShareModal not available');
                    }
                } catch (err) { console.error('initForPost share handler error', err); }
            });
        }
        // Follow/Unfollow button inside posts
        const followBtn = postEl.querySelector('.follow-btn, .unfollow-btn');
        if (followBtn) {
            followBtn.addEventListener('click', function(ev){
                try {
                    ev.preventDefault(); ev.stopPropagation();
                    const userId = this.dataset.userId || this.getAttribute('data-user-id');
                    if (!userId) return;
                    // read CSRF token from page
                    const csrfEl = document.querySelector('input[name="csrf_token"]') || document.getElementById('csrf-token');
                    const csrf = csrfEl ? (csrfEl.value || csrfEl.getAttribute('value')) : '';
                    const btn = this;
                    btn.disabled = true;
                    fetch(`/follow_user/${userId}`, {
                        method: 'POST',
                        credentials: 'same-origin',
                        headers: csrf ? { 'X-CSRFToken': csrf, 'Content-Type': 'application/json' } : { 'Content-Type': 'application/json' }
                    }).then(r => r.json()).then(data => {
                        if (data && data.success) {
                            if (data.action === 'followed') {
                                btn.textContent = 'Following';
                                btn.classList.add('unfollow-btn');
                                btn.classList.remove('follow-btn');
                            } else {
                                btn.textContent = 'Follow';
                                btn.classList.add('follow-btn');
                                btn.classList.remove('unfollow-btn');
                            }
                        } else {
                            console.warn('follow action failed', data);
                        }
                    }).catch(err => { console.error('follow action error', err); }).finally(() => { btn.disabled = false; });
                } catch (err) { console.error('initForPost follow handler error', err); }
            });
        }
        postEl.dataset.controlsInitialized = '1';
    }

    function initDynamicPostControls() {
        const container = document.getElementById('posts-container');
        if (!container) return;
        const posts = container.querySelectorAll('.post');
        posts.forEach(p => initForPost(p));
    }

    // Expose globally so template code can call after render
    window.initDynamicPostControls = initDynamicPostControls;

    // Also auto-run on DOMContentLoaded for initial server-rendered posts
    document.addEventListener('DOMContentLoaded', function(){
        try { setTimeout(initDynamicPostControls, 200); } catch(e){}
    });
})();
