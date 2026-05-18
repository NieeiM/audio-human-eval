// Experiment page JavaScript functionality

function fetchWithTimeout(url, options, timeoutMs) {
    timeoutMs = timeoutMs || 30000;
    var controller = new AbortController();
    var timeoutId = setTimeout(function() { controller.abort(); }, timeoutMs);

    return fetch(url, Object.assign({}, options, { signal: controller.signal }))
        .finally(function() { clearTimeout(timeoutId); });
}

document.addEventListener('DOMContentLoaded', function() {
    if ('scrollRestoration' in history) {
        history.scrollRestoration = 'manual';
    }
    if (sessionStorage.getItem('scrollToTopOnNextQuestion') === '1') {
        window.scrollTo({ top: 0, behavior: 'auto' });
        sessionStorage.removeItem('scrollToTopOnNextQuestion');
    }

    var scoringForm = document.getElementById('scoringForm');
    var submitBtn = document.getElementById('submitBtn');
    var prevBtn = document.getElementById('prevBtn');
    var loadingModal = new bootstrap.Modal(document.getElementById('loadingModal'));

    var saveTimeout = null;
    var isSubmitting = false;

    initializeSliders();

    // Warn user if navigating away during submission
    window.addEventListener('beforeunload', function(e) {
        if (isSubmitting) {
            e.preventDefault();
            e.returnValue = '';
        }
    });

    // Handle form submission
    scoringForm.addEventListener('submit', function(e) {
        e.preventDefault();
        if (isSubmitting) {
            return;
        }
        isSubmitting = true;
        if (saveTimeout) {
            clearTimeout(saveTimeout);
            saveTimeout = null;
        }

        var formData = new FormData(scoringForm);
        var scores = {};

        for (var pair of formData.entries()) {
            var key = pair[0], value = pair[1];
            if (key.startsWith('score_')) {
                var parts = key.replace('score_', '').split('_');
                if (parts.length >= 2) {
                    var metricName = parts[0];
                    var systemId = parts.slice(1).join('_');

                    if (!scores[systemId]) {
                        scores[systemId] = {};
                    }
                    scores[systemId][metricName] = parseInt(value);
                }
            }
        }

        var responseTime = Date.now() - questionStartTime;

        var submissionData = {
            scores: scores,
            response_time_ms: responseTime,
            question_index: currentQuestionIndex
        };

        loadingModal.show();
        submitBtn.disabled = true;

        fetchWithTimeout('/experiment/' + experimentName + '/submit', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify(submissionData)
        }, 30000)
        .then(function(response) {
            if (response.status === 409) {
                // Server already advanced past this question - answer was likely saved
                loadingModal.hide();
                sessionStorage.setItem('scrollToTopOnNextQuestion', '1');
                window.location.reload();
                return null;
            }
            return response.json();
        })
        .then(function(data) {
            if (data === null) return; // Handled by 409 branch
            loadingModal.hide();

            if (data.success) {
                sessionStorage.setItem('scrollToTopOnNextQuestion', '1');
                window.location.reload();
            } else {
                alert(uiText.submission_failed + (data.error || uiText.unknown_error));
                submitBtn.disabled = false;
                isSubmitting = false;
            }
        })
        .catch(function(error) {
            loadingModal.hide();
            console.error('Error:', error);

            if (error.name === 'AbortError') {
                if (confirm(uiText.submission_timeout || 'Request timed out. Your answer may have been saved. Reload to check?')) {
                    window.location.reload();
                } else {
                    submitBtn.disabled = false;
                    isSubmitting = false;
                }
            } else {
                alert(uiText.submission_failed_network);
                submitBtn.disabled = false;
                isSubmitting = false;
            }
        });
    });

    // Handle previous button click
    if (prevBtn) {
        prevBtn.addEventListener('click', function() {
            if (canGoBack) {
                if (saveTimeout) {
                    clearTimeout(saveTimeout);
                    saveTimeout = null;
                }
                fetchWithTimeout('/experiment/' + experimentName + '/previous', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                    }
                }, 15000)
                .then(function(response) { return response.json(); })
                .then(function(data) {
                    if (data.success) {
                        window.location.reload();
                    } else {
                        alert(uiText.previous_failed + (data.error || uiText.unknown_error));
                    }
                })
                .catch(function(error) {
                    console.error('Error:', error);
                    alert(uiText.previous_failed_network);
                });
            }
        });
    }

    function initializeSliders() {
        var sliders = document.querySelectorAll('input[type="range"]:not(#seekBar):not(#volumeSlider)');

        sliders.forEach(function(slider) {
            var valueDisplay = document.getElementById(slider.id.replace('slider_', 'value_'));

            slider.addEventListener('input', function() {
                if (valueDisplay) {
                    valueDisplay.textContent = this.value;
                }
                debouncedSaveCurrentAnswers();
            });

            if (valueDisplay) {
                valueDisplay.textContent = slider.value;
            }
        });
    }

    function debouncedSaveCurrentAnswers() {
        if (saveTimeout) {
            clearTimeout(saveTimeout);
        }

        saveTimeout = setTimeout(function() {
            saveCurrentAnswers();
        }, 500);
    }

    function saveCurrentAnswers() {
        if (isSubmitting) {
            return;
        }
        var formData = new FormData(scoringForm);
        var scores = {};

        for (var pair of formData.entries()) {
            var key = pair[0], value = pair[1];
            if (key.startsWith('score_')) {
                var parts = key.replace('score_', '').split('_');
                if (parts.length >= 2) {
                    var metricName = parts[0];
                    var systemId = parts.slice(1).join('_');

                    if (!scores[systemId]) {
                        scores[systemId] = {};
                    }
                    scores[systemId][metricName] = parseInt(value);
                }
            }
        }

        var responseTime = Date.now() - questionStartTime;

        var submissionData = {
            scores: scores,
            response_time_ms: responseTime,
            question_index: currentQuestionIndex,
            save_only: true
        };

        fetchWithTimeout('/experiment/' + experimentName + '/save', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify(submissionData)
        }, 10000)
        .then(function(response) { return response.json(); })
        .then(function(data) {
            if (!data.success && !data.ignored) {
                console.error('Failed to save answers:', data.error);
            }
        })
        .catch(function(error) {
            console.error('Error saving answers:', error);
        });
    }

    // Keyboard shortcuts
    document.addEventListener('keydown', function(e) {
        if (e.ctrlKey && e.key === 'Enter') {
            e.preventDefault();
            if (isFormValid()) {
                scoringForm.dispatchEvent(new Event('submit'));
            }
        }

        if (e.ctrlKey && e.key === 'ArrowLeft' && canGoBack) {
            e.preventDefault();
            prevBtn.click();
        }

        if (e.key >= '1' && e.key <= '5') {
            var visibleSliders = document.querySelectorAll('input[type="range"]:not([disabled])');
            if (visibleSliders.length === 1) {
                var slider = visibleSliders[0];
                slider.value = e.key;
                slider.dispatchEvent(new Event('input'));
            }
        }
    });

    function isFormValid() {
        var requiredSliders = document.querySelectorAll('input[type="range"][required]:not(#seekBar):not(#volumeSlider)');

        for (var i = 0; i < requiredSliders.length; i++) {
            var slider = requiredSliders[i];
            if (!slider.value || slider.value < slider.min || slider.value > slider.max) {
                return false;
            }
        }

        return true;
    }

    function updateSubmitButton() {
        if (isFormValid()) {
            submitBtn.disabled = false;
            submitBtn.textContent = isLastQuestion ? uiText.submit_button_ready : uiText.next_button_ready;
        } else {
            submitBtn.disabled = true;
            submitBtn.textContent = uiText.complete_all_ratings;
        }
    }

    var allSliders = document.querySelectorAll('input[type="range"]:not(#seekBar):not(#volumeSlider)');
    allSliders.forEach(function(slider) {
        slider.addEventListener('change', updateSubmitButton);
        slider.addEventListener('input', updateSubmitButton);
    });

    updateSubmitButton();

    var audioElements = document.querySelectorAll('audio');
    audioElements.forEach(function(audio) {
        audio.addEventListener('play', function() {
            audioElements.forEach(function(otherAudio) {
                if (otherAudio !== audio) {
                    otherAudio.pause();
                }
            });
        });
    });
});
