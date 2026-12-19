#import <Foundation/Foundation.h>
int main() {
  @autoreleasepool {
    NSFileHandle *input = NSFileHandle.fileHandleWithStandardInput;
    NSData *bytes = [input readDataToEndOfFile];
    NSString *text = [[NSString alloc] initWithData:bytes encoding:NSUTF8StringEncoding];
    if (!text) return 2;
    NSString *simple = [text stringByApplyingTransform:@"Traditional-Simplified" reverse:NO];
    if (!simple) return 3;
    [NSFileHandle.fileHandleWithStandardOutput writeData:[simple dataUsingEncoding:NSUTF8StringEncoding]];
  }
  return 0;
}
