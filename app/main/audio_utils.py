import os
import base64
import hashlib
from io import BytesIO

try:
    import librosa
    import numpy as np
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    HAS_LIBROSA = True
except ImportError:
    HAS_LIBROSA = False

from app.main.subject_pool import resolve_subject_pool_asset_path, uses_subject_pool

def generate_mel_spectrogram(audio_path, cache_dir='app/static/cache/mel', experiment_name=None):
    if not HAS_LIBROSA:
        return None

    actual_path = convert_web_path_to_filesystem(audio_path, experiment_name)
    
    if not os.path.exists(actual_path):
        print(f"Audio file not found: {actual_path}")
        return None
    
    # Create cache directory if it doesn't exist
    os.makedirs(cache_dir, exist_ok=True)
    
    # Generate cache filename based on audio file hash
    audio_hash = get_file_hash(actual_path)
    cache_filename = f"{audio_hash}.png"
    cache_path = os.path.join(cache_dir, cache_filename)
    
    # Check if cached version exists
    if os.path.exists(cache_path):
        with open(cache_path, 'rb') as f:
            img_data = f.read()
        return base64.b64encode(img_data).decode('utf-8')
    
    try:
        # Load audio file
        y, sr = librosa.load(actual_path, sr=None)
        
        # Generate mel spectrogram
        mel_spec = librosa.feature.melspectrogram(
            y=y, 
            sr=sr, 
            n_mels=128, 
            fmax=8000,
            hop_length=512,
            n_fft=2048
        )
        
        # Convert to dB scale
        mel_spec_db = librosa.power_to_db(mel_spec, ref=np.max)
        
        # Create figure
        plt.figure(figsize=(10, 4))
        plt.subplot(1, 1, 1)
        
        # Plot mel spectrogram
        librosa.display.specshow(
            mel_spec_db, 
            sr=sr, 
            hop_length=512,
            x_axis='time', 
            y_axis='mel',
            fmax=8000,
            cmap='viridis'
        )
        
        plt.colorbar(format='%+2.0f dB')
        plt.title('Mel Spectrogram')
        plt.tight_layout()
        
        # Save to BytesIO
        img_buffer = BytesIO()
        plt.savefig(img_buffer, format='png', dpi=100, bbox_inches='tight')
        img_buffer.seek(0)
        
        # Save to cache
        with open(cache_path, 'wb') as f:
            f.write(img_buffer.getvalue())
        
        # Convert to base64
        img_data = img_buffer.getvalue()
        img_base64 = base64.b64encode(img_data).decode('utf-8')
        
        plt.close()  # Close figure to free memory
        
        return img_base64
        
    except Exception as e:
        print(f"Error generating mel spectrogram for {actual_path}: {e}")
        return None

def convert_web_path_to_filesystem(web_path, experiment_name=None):
    """
    Convert web path (like /static/audio/samples/file.wav) to filesystem path
    or handle relative paths from experiment directories
    
    Args:
        web_path: Web path starting with /static/ or relative filesystem path
        experiment_name: Name of the experiment (needed for relative paths)
        
    Returns:
        Absolute filesystem path
    """
    if web_path.startswith('/static/'):
        # Remove leading /static/ and prepend with actual static directory
        relative_path = web_path[8:]  # Remove '/static/'
        return os.path.join('app', 'static', relative_path)
    elif web_path.startswith('/'):
        # Absolute path starting with /
        return web_path
    else:
        # Relative path - if experiment_name is provided, assume it's relative to experiment directory
        if experiment_name:
            if uses_subject_pool(experiment_name):
                return resolve_subject_pool_asset_path(experiment_name, web_path)
            from flask import current_app
            experiment_dir = os.path.join(current_app.config['EXPERIMENTS_DIR'], experiment_name)
            return os.path.join(experiment_dir, web_path)
        else:
            # Assume it's already a filesystem path (could be relative or absolute)
            return web_path

def get_file_hash(file_path):
    """Generate MD5 hash of file for caching"""
    hash_md5 = hashlib.md5()
    try:
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                hash_md5.update(chunk)
        # Also include file modification time in hash
        mtime = str(os.path.getmtime(file_path))
        hash_md5.update(mtime.encode())
        return hash_md5.hexdigest()
    except:
        return hashlib.md5(file_path.encode()).hexdigest()

def clear_mel_cache(cache_dir='app/static/cache/mel'):
    """Clear mel spectrogram cache directory"""
    if os.path.exists(cache_dir):
        for filename in os.listdir(cache_dir):
            if filename.endswith('.png'):
                os.remove(os.path.join(cache_dir, filename))

def pregenerate_all_mel_spectrograms():
    if not HAS_LIBROSA:
        print("librosa not installed, skipping mel spectrogram pre-generation")
        return True, {'skipped': True}

    from app.main.utils import get_available_experiments, load_questions

    print("Starting mel spectrogram pre-generation...")
    results = {}
    total_generated = 0
    total_cached = 0
    total_failed = 0
    
    experiments = get_available_experiments()
    
    for experiment_name in experiments:
        print(f"Processing experiment: {experiment_name}")
        questions = load_questions(experiment_name)
        
        if not questions:
            print(f"No questions found for experiment: {experiment_name}")
            continue
            
        for i, question in enumerate(questions):
            question_id = question.get('question_id', f'question_{i}')
            
            # Process GT audio mel spectrogram
            if question.get('show_gt_audio_mel') and question.get('gt_audio_path'):
                gt_path = question['gt_audio_path']
                print(f"Generating GT mel for {question_id}: {gt_path}")
                
                # Check if already cached
                actual_path = convert_web_path_to_filesystem(gt_path, experiment_name)
                if os.path.exists(actual_path):
                    audio_hash = get_file_hash(actual_path)
                    cache_path = os.path.join('app/static/cache/mel', f"{audio_hash}.png")
                    
                    if os.path.exists(cache_path):
                        print(f"GT mel already cached for {question_id}")
                        total_cached += 1
                        results[f"{experiment_name}_{question_id}_gt"] = "cached"
                    else:
                        gt_mel = generate_mel_spectrogram(gt_path, experiment_name=experiment_name)
                        if gt_mel:
                            print(f"GT mel generated successfully for {question_id}")
                            total_generated += 1
                            results[f"{experiment_name}_{question_id}_gt"] = "generated"
                        else:
                            print(f"Failed to generate GT mel for {question_id}")
                            total_failed += 1
                            results[f"{experiment_name}_{question_id}_gt"] = "failed"
                else:
                    print(f"GT audio file not found: {actual_path}")
                    total_failed += 1
                    results[f"{experiment_name}_{question_id}_gt"] = "file_not_found"
            
            # Process Generated audio mel spectrogram for systems
            if 'systems' in question:
                for system in question['systems']:
                    if 'audio_path' in system:
                        # For SR tasks, always show mel spectrograms for generated audio
                        # For other tasks, check if show_gen_audio_mel is enabled
                        should_show_mel = (
                            question.get('task_type') == 'sr' or 
                            question.get('show_gen_audio_mel', False)
                        )
                        
                        if should_show_mel:
                            system_path = system['audio_path']
                            system_id = system.get('system_id', 'unknown')
                            print(f"Generating system mel for {question_id} - {system_id}: {system_path}")
                            
                            # Check if already cached
                            actual_path = convert_web_path_to_filesystem(system_path, experiment_name)
                            if os.path.exists(actual_path):
                                audio_hash = get_file_hash(actual_path)
                                cache_path = os.path.join('app/static/cache/mel', f"{audio_hash}.png")
                                
                                if os.path.exists(cache_path):
                                    print(f"System mel already cached for {question_id} - {system_id}")
                                    total_cached += 1
                                    results[f"{experiment_name}_{question_id}_{system_id}"] = "cached"
                                else:
                                    system_mel = generate_mel_spectrogram(system_path, experiment_name=experiment_name)
                                    if system_mel:
                                        print(f"System mel generated successfully for {question_id} - {system_id}")
                                        total_generated += 1
                                        results[f"{experiment_name}_{question_id}_{system_id}"] = "generated"
                                    else:
                                        print(f"Failed to generate system mel for {question_id} - {system_id}")
                                        total_failed += 1
                                        results[f"{experiment_name}_{question_id}_{system_id}"] = "failed"
                            else:
                                print(f"System audio file not found: {actual_path}")
                                total_failed += 1
                                results[f"{experiment_name}_{question_id}_{system_id}"] = "file_not_found"
            
            # Process Prompt audio mel spectrogram (for audio prompts)
            if question.get('show_prompt_mel') and question.get('prompt'):
                prompt = question['prompt']
                # Check if prompt is an audio file path
                if prompt.endswith('.wav') or prompt.endswith('.mp3') or prompt.endswith('.flac'):
                    print(f"Generating prompt mel for {question_id}: {prompt}")
                    
                    # Check if already cached
                    actual_path = convert_web_path_to_filesystem(prompt, experiment_name)
                    if os.path.exists(actual_path):
                        audio_hash = get_file_hash(actual_path)
                        cache_path = os.path.join('app/static/cache/mel', f"{audio_hash}.png")
                        
                        if os.path.exists(cache_path):
                            print(f"Prompt mel already cached for {question_id}")
                            total_cached += 1
                            results[f"{experiment_name}_{question_id}_prompt"] = "cached"
                        else:
                            prompt_mel = generate_mel_spectrogram(prompt, experiment_name=experiment_name)
                            if prompt_mel:
                                print(f"Prompt mel generated successfully for {question_id}")
                                total_generated += 1
                                results[f"{experiment_name}_{question_id}_prompt"] = "generated"
                            else:
                                print(f"Failed to generate prompt mel for {question_id}")
                                total_failed += 1
                                results[f"{experiment_name}_{question_id}_prompt"] = "failed"
                    else:
                        print(f"Prompt audio file not found: {actual_path}")
                        total_failed += 1
                        results[f"{experiment_name}_{question_id}_prompt"] = "file_not_found"
    
    print(f"Mel spectrogram pre-generation completed:")
    print(f"  - Generated: {total_generated}")
    print(f"  - Cached: {total_cached}")
    print(f"  - Failed: {total_failed}")
    
    if total_failed > 0:
        print("WARNING: Some mel spectrograms failed to generate!")
        failed_items = [k for k, v in results.items() if v in ['failed', 'file_not_found']]
        for item in failed_items:
            print(f"  - {item}: {results[item]}")
        
        # Don't start if there are failures
        return False, results
    
    return True, results

def get_cached_mel_spectrogram(audio_path, cache_dir='app/static/cache/mel', experiment_name=None):
    if not HAS_LIBROSA:
        return None

    actual_path = convert_web_path_to_filesystem(audio_path, experiment_name)
    
    if not os.path.exists(actual_path):
        print(f"Audio file not found: {actual_path}")
        return None
    
    # Generate cache filename based on audio file hash
    audio_hash = get_file_hash(actual_path)
    cache_filename = f"{audio_hash}.png"
    cache_path = os.path.join(cache_dir, cache_filename)
    
    # Check if cached version exists
    if os.path.exists(cache_path):
        try:
            with open(cache_path, 'rb') as f:
                img_data = f.read()
            return base64.b64encode(img_data).decode('utf-8')
        except Exception as e:
            print(f"Error reading cached mel spectrogram: {e}")
            return None
    else:
        print(f"Cached mel spectrogram not found: {cache_path}")
        return None
