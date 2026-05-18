// Admin dashboard JavaScript functionality

document.addEventListener('DOMContentLoaded', function() {
    let currentChart = null;
    
    // Handle experiment selection
    const experimentItems = document.querySelectorAll('.experiment-item');
    
    experimentItems.forEach(item => {
        item.addEventListener('click', function() {
            // Update active state
            experimentItems.forEach(i => i.classList.remove('active'));
            this.classList.add('active');
            
            const experimentName = this.dataset.experiment;
            loadExperimentAnalysis(experimentName);
        });
    });
    
    function loadExperimentAnalysis(experimentName) {
        const analysisContent = document.getElementById('analysis-content');
        
        // Show loading state
        analysisContent.innerHTML = `
            <div class="card">
                <div class="card-body text-center">
                    <div class="spinner-border" role="status">
                        <span class="visually-hidden">Loading...</span>
                    </div>
                    <div class="mt-2">Loading analysis data...</div>
                </div>
            </div>
        `;
        
        // Load experiment statistics
        fetch(`/admin/api/experiment/${experimentName}/stats`)
            .then(response => response.json())
            .then(data => {
                if (data.error) {
                    showError(data.error);
                    return;
                }
                
                renderAnalysisResults(experimentName, data);
            })
            .catch(error => {
                console.error('Error loading stats:', error);
                showError('Failed to load statistics data');
            });
    }
    
    function renderAnalysisResults(experimentName, stats) {
        const analysisContent = document.getElementById('analysis-content');
        
        let html = `
            <div class="card mb-4">
                <div class="card-header">
                    <h5>Experiment Overview - ${experimentName}</h5>
                </div>
                <div class="card-body">
                    <div class="row">
                        <div class="col-md-3">
                            <div class="text-center">
                                <h4 class="text-primary">${stats.total_responses}</h4>
                                <small class="text-muted">Total Responses</small>
                            </div>
                        </div>
                        <div class="col-md-3">
                            <div class="text-center">
                                <h4 class="text-success">${stats.unique_users}</h4>
                                <small class="text-muted">Participating Users</small>
                            </div>
                        </div>
                        <div class="col-md-3">
                            <div class="text-center">
                                <h4 class="text-info">${stats.unique_questions}</h4>
                                <small class="text-muted">Question Count</small>
                            </div>
                        </div>
                        <div class="col-md-3">
                            <div class="text-center">
                                <h4 class="text-warning">${Object.keys(stats.metrics_stats).length}</h4>
                                <small class="text-muted">Evaluation Metrics</small>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        `;
        
        // Task type grouped metrics analysis
        if (stats.task_type_stats && Object.keys(stats.task_type_stats).length > 0) {
            Object.entries(stats.task_type_stats).forEach(([taskType, taskStats]) => {
                if (taskStats.metrics_stats && Object.keys(taskStats.metrics_stats).length > 0) {
                    html += `
                        <div class="card mb-4">
                            <div class="card-header">
                                <h5>Metric Analysis - ${taskType.toUpperCase()}</h5>
                                <small class="text-muted">
                                    ${taskStats.total_responses} responses | 
                                    ${taskStats.unique_users} users | 
                                    ${taskStats.unique_questions} questions
                                </small>
                            </div>
                            <div class="card-body">
                                <div class="row">
                    `;
                    
                    Object.entries(taskStats.metrics_stats).forEach(([metric, metricStats]) => {
                        const chartId = `chart-${taskType}-${metric}`;
                        const loadingId = `chart-loading-${taskType}-${metric}`;
                        
                        html += `
                            <div class="col-md-6 mb-4">
                                <h6>${metric} Metric</h6>
                                <div class="chart-container">
                                    <img id="${chartId}" alt="${metric} Score Distribution - ${taskType}" 
                                         style="display: none;" />
                                    <div id="${loadingId}" class="text-center">
                                        <div class="spinner-border spinner-border-sm" role="status">
                                            <span class="visually-hidden">Loading...</span>
                                        </div>
                                        <div class="mt-2 small">Loading chart...</div>
                                    </div>
                                </div>
                                <table class="table table-sm stats-table">
                                    <thead>
                                        <tr>
                                                                            <th>Statistic</th>
                                <th>Value</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        <tr><td>Sample Count</td><td>${metricStats.count}</td></tr>
                                        <tr><td>Mean</td><td>${metricStats.mean.toFixed(3)}</td></tr>
                                        <tr><td>Standard Deviation</td><td>${metricStats.std.toFixed(3)}</td></tr>
                                        <tr><td>Median</td><td>${metricStats.median.toFixed(3)}</td></tr>
                                        <tr><td>Minimum</td><td>${metricStats.min}</td></tr>
                                        <tr><td>Maximum</td><td>${metricStats.max}</td></tr>
                                    </tbody>
                                </table>
                            </div>
                        `;
                    });
                    
                    html += `
                                </div>
                            </div>
                        </div>
                    `;
                }
            });
        }
        
        // Task type analysis section
        html += `
            <div class="card mb-4">
                <div class="card-header">
                                                <h5>Task Type Analysis</h5>
                </div>
                <div class="card-body" id="task-analysis">
                    <div class="text-center">
                        <div class="spinner-border spinner-border-sm" role="status">
                            <span class="visually-hidden">Loading...</span>
                        </div>
                                                    <span class="ms-2">Loading task analysis...</span>
                    </div>
                </div>
            </div>
        `;
        
        analysisContent.innerHTML = html;
        
        // Load charts for each task type and metric
        if (stats.task_type_stats) {
            Object.entries(stats.task_type_stats).forEach(([taskType, taskStats]) => {
                if (taskStats.metrics_stats) {
                    Object.keys(taskStats.metrics_stats).forEach(metric => {
                        loadMetricChart(experimentName, metric, taskType);
                    });
                }
            });
        }
        
        // Load task type analysis
        loadTaskAnalysis(experimentName);
    }
    
    function loadMetricChart(experimentName, metric, taskType = null) {
        const url = taskType 
            ? `/admin/api/experiment/${experimentName}/plot/${metric}?task_type=${taskType}`
            : `/admin/api/experiment/${experimentName}/plot/${metric}`;
            
        const chartId = taskType ? `chart-${taskType}-${metric}` : `chart-${metric}`;
        const loadingId = taskType ? `chart-loading-${taskType}-${metric}` : `chart-loading-${metric}`;
        
        fetch(url)
            .then(response => response.json())
            .then(data => {
                const imgElement = document.getElementById(chartId);
                const loadingElement = document.getElementById(loadingId);
                
                if (data.error) {
                    const displayName = taskType ? `${taskType.toUpperCase()} - ${metric}` : metric;
                    console.error(`Error loading chart for ${displayName}:`, data.error);
                    if (loadingElement) {
                        loadingElement.innerHTML = `
                            <div class="alert alert-warning">
                                <small>Unable to load ${displayName} chart</small>
                            </div>
                        `;
                    }
                    return;
                }
                
                if (imgElement && data.plot) {
                    // Set image source
                    imgElement.src = `data:image/png;base64,${data.plot}`;
                    imgElement.onload = function() {
                        // Hide loading and show image
                        if (loadingElement) {
                            loadingElement.style.display = 'none';
                        }
                        imgElement.style.display = 'block';
                    };
                    imgElement.onerror = function() {
                        // Handle image loading error
                        if (loadingElement) {
                            loadingElement.innerHTML = `
                                <div class="alert alert-danger">
                                    <small>Chart loading failed</small>
                                </div>
                            `;
                        }
                    };
                } else {
                    const displayName = taskType ? `${taskType.toUpperCase()} - ${metric}` : metric;
                    if (loadingElement) {
                        loadingElement.innerHTML = `
                            <div class="alert alert-info">
                                <small>No ${displayName} data available</small>
                            </div>
                        `;
                    }
                }
            })
            .catch(error => {
                const displayName = taskType ? `${taskType.toUpperCase()} - ${metric}` : metric;
                console.error(`Error loading chart for ${displayName}:`, error);
                if (loadingElement) {
                    loadingElement.innerHTML = `
                        <div class="alert alert-danger">
                            <small>Network error, unable to load chart</small>
                        </div>
                    `;
                }
            });
    }
    
    function loadTaskAnalysis(experimentName) {
        fetch(`/admin/api/experiment/${experimentName}/task_summary`)
            .then(response => response.json())
            .then(data => {
                if (data.error) {
                    document.getElementById('task-analysis').innerHTML = 
                        `<div class="alert alert-warning">${data.error}</div>`;
                    return;
                }
                
                renderTaskAnalysis(data);
            })
            .catch(error => {
                console.error('Error loading task analysis:', error);
                document.getElementById('task-analysis').innerHTML = 
                    '<div class="alert alert-danger">Failed to load task analysis</div>';
            });
    }
    
    function renderTaskAnalysis(taskData) {
        const taskAnalysisDiv = document.getElementById('task-analysis');
        
        if (Object.keys(taskData).length === 0) {
            taskAnalysisDiv.innerHTML = '<div class="alert alert-info">No task type data available</div>';
            return;
        }
        
        let html = '<div class="row">';
        
        Object.entries(taskData).forEach(([taskType, taskStats]) => {
            html += `
                <div class="col-md-6 mb-3">
                    <div class="card">
                        <div class="card-header">
                            <h6 class="mb-0">${taskType.toUpperCase()}</h6>
                        </div>
                        <div class="card-body">
                            <p class="mb-2">
                                                        <strong>Total Responses:</strong> ${taskStats.total_responses}<br>
                        <strong>Question Count:</strong> ${taskStats.unique_questions}
                            </p>
                            
                            <h6>Metric Statistics:</h6>
                            <table class="table table-sm">
                                <thead>
                                    <tr>
                                        <th>Metric</th>
                                        <th>Mean</th>
                                        <th>Std Dev</th>
                                        <th>Count</th>
                                    </tr>
                                </thead>
                                <tbody>
            `;
            
            Object.entries(taskStats.metrics).forEach(([metric, metricStats]) => {
                html += `
                    <tr>
                        <td>${metric}</td>
                        <td>${metricStats.mean.toFixed(3)}</td>
                        <td>${metricStats.std.toFixed(3)}</td>
                        <td>${metricStats.count}</td>
                    </tr>
                `;
            });
            
            html += `
                                </tbody>
                            </table>
                        </div>
                    </div>
                </div>
            `;
        });
        
        html += '</div>';
        taskAnalysisDiv.innerHTML = html;
    }
    
    function showError(message) {
        const analysisContent = document.getElementById('analysis-content');
        analysisContent.innerHTML = `
            <div class="card">
                <div class="card-body">
                    <div class="alert alert-danger">
                                                    <h5>Error</h5>
                        <p class="mb-0">${message}</p>
                    </div>
                </div>
            </div>
        `;
    }
    
    // Auto-refresh functionality
    let autoRefreshInterval;
    
    function startAutoRefresh() {
        autoRefreshInterval = setInterval(() => {
            const activeExperiment = document.querySelector('.experiment-item.active');
            if (activeExperiment) {
                const experimentName = activeExperiment.dataset.experiment;
                loadExperimentAnalysis(experimentName);
            }
        }, 30000); // Refresh every 30 seconds
    }
    
    function stopAutoRefresh() {
        if (autoRefreshInterval) {
            clearInterval(autoRefreshInterval);
        }
    }
    
    // Start auto-refresh when page loads
    startAutoRefresh();
    
    // Stop auto-refresh when page is hidden
    document.addEventListener('visibilitychange', function() {
        if (document.hidden) {
            stopAutoRefresh();
        } else {
            startAutoRefresh();
        }
    });
});